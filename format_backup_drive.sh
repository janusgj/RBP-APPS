#!/usr/bin/env bash
set -euo pipefail

# Format a removable flash-drive partition for Alamode backups.
# This script erases the selected partition.

BACKUP_LABEL="Backups"
BACKUP_ROOT_DIR="Backups"
BACKUP_ARCHIVE_DIR="archives"
BACKUP_MANIFEST_DIR="manifests"
BACKUP_DRIVE_MARKER=".alamode_backup_drive.json"

DEVICE_PATH=""
FORCE=0

log() {
  printf "[INFO] %s\n" "$*" >&2
}

warn() {
  printf "[WARN] %s\n" "$*" >&2
}

error() {
  printf "[ERROR] %s\n" "$*" >&2
}

usage() {
  cat <<EOF
Usage:
  $0 [--device /dev/sdX1] [--force]

Options:
  --device <path>   Select a specific removable partition to format.
  --force           Skip confirmation prompts.
  -h, --help        Show this help.
EOF
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    error "Missing required command: $cmd"
    exit 1
  fi
}

has_udisksctl_format() {
  udisksctl help 2>/dev/null | grep -qiE '^\s*format\s+'
}

run_mkfs_fat() {
  local device="$1"
  local formatter=""
  if command -v mkfs.fat >/dev/null 2>&1; then
    formatter="mkfs.fat"
  elif command -v mkfs.vfat >/dev/null 2>&1; then
    formatter="mkfs.vfat"
  else
    error "Neither mkfs.fat nor mkfs.vfat is installed."
    error "Install dosfstools package and retry."
    return 1
  fi

  if [[ "$EUID" -eq 0 ]]; then
    "$formatter" -F 32 -n "$BACKUP_LABEL" "$device"
  else
    sudo "$formatter" -F 32 -n "$BACKUP_LABEL" "$device"
  fi
}

format_partition() {
  local device="$1"

  if has_udisksctl_format; then
    if udisksctl format -b "$device" --type vfat --label "$BACKUP_LABEL"; then
      return 0
    fi
    warn "udisksctl format failed; trying mkfs fallback..."
  else
    warn "udisksctl format command is unavailable on this system; using mkfs fallback."
  fi

  run_mkfs_fat "$device"
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --device)
        DEVICE_PATH="${2:-}"
        shift 2
        ;;
      --force)
        FORCE=1
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        error "Unknown option: $1"
        usage
        exit 1
        ;;
    esac
  done
}

confirm_or_exit() {
  local prompt="$1"
  if (( FORCE == 1 )); then
    return 0
  fi
  local answer=""
  read -r -p "${prompt} [y/N]: " answer
  if [[ ! "$answer" =~ ^([yY]|yes|YES)$ ]]; then
    error "Aborted by operator."
    exit 1
  fi
}

confirm_format_word_or_exit() {
  if (( FORCE == 1 )); then
    return 0
  fi
  local answer=""
  read -r -p "Type FORMAT to continue: " answer
  if [[ "$answer" != "FORMAT" ]]; then
    error "Confirmation word mismatch. Aborted."
    exit 1
  fi
}

is_removable_partition() {
  local device="$1"
  local rm=""
  local type=""
  rm="$(lsblk -no RM "$device" 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
  type="$(lsblk -no TYPE "$device" 2>/dev/null | head -n1 | tr -d '[:space:]' || true)"
  [[ "$rm" == "1" && "$type" == "part" ]]
}

choose_device_interactive() {
  local candidates=()
  local line=""
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    candidates+=("$line")
  done < <(lsblk -rpo NAME,TYPE,RM,SIZE,MOUNTPOINT,LABEL | awk '$2=="part" && $3=="1" {print $1 "|" $4 "|" $5 "|" $6}')

  if [[ ${#candidates[@]} -eq 0 ]]; then
    error "No mounted or unmounted removable partitions were detected."
    error "Insert a flash drive and try again."
    exit 1
  fi

  if [[ ${#candidates[@]} -eq 1 ]]; then
    DEVICE_PATH="${candidates[0]%%|*}"
    return 0
  fi

  printf "Detected removable partitions:\n"
  local idx=1
  local row=""
  for row in "${candidates[@]}"; do
    local dev size mnt label
    IFS='|' read -r dev size mnt label <<< "$row"
    printf "  %d) %s  size=%s  mount=%s  label=%s\n" "$idx" "$dev" "${size:-?}" "${mnt:-(not-mounted)}" "${label:-(none)}"
    idx=$((idx+1))
  done

  local pick=""
  read -r -p "Select partition number to format: " pick
  if [[ ! "$pick" =~ ^[0-9]+$ ]] || (( pick < 1 || pick > ${#candidates[@]} )); then
    error "Invalid selection."
    exit 1
  fi

  DEVICE_PATH="${candidates[pick-1]%%|*}"
}

extract_mount_point_from_udisksctl() {
  local text="$1"
  # Example: Mounted /dev/sdb1 at /media/user/Backups.
  printf "%s" "$text" | sed -n 's/.* at \(\/[^.]*\)\.?$/\1/p' | tail -n1
}

mount_partition() {
  local device="$1"
  local output=""
  local mount_point=""

  output="$(udisksctl mount -b "$device" 2>&1 || true)"
  mount_point="$(extract_mount_point_from_udisksctl "$output")"
  if [[ -n "$mount_point" && -d "$mount_point" ]]; then
    printf "%s\n" "$mount_point"
    return 0
  fi

  mount_point="$(lsblk -no MOUNTPOINT "$device" 2>/dev/null | head -n1 | xargs || true)"
  if [[ -n "$mount_point" && -d "$mount_point" ]]; then
    printf "%s\n" "$mount_point"
    return 0
  fi

  error "Unable to determine mount point after formatting."
  error "udisksctl output: ${output:-<empty>}"
  return 1
}

write_marker_file() {
  local mount_point="$1"
  local marker_path="$mount_point/$BACKUP_ROOT_DIR/$BACKUP_DRIVE_MARKER"
  local created_at
  created_at="$(date '+%Y-%m-%d %H:%M:%S %Z')"
  local owner_user
  owner_user="${SUDO_USER:-${USER:-unknown}}"

  cat > "$marker_path" <<EOF
{
  "backup_root": "${BACKUP_ROOT_DIR}",
  "label": "${BACKUP_LABEL}",
  "created_at": "${created_at}",
  "owner_user": "${owner_user}",
  "script": "format_backup_drive.sh"
}
EOF
}

main() {
  parse_args "$@"

  require_cmd lsblk
  require_cmd udisksctl
  require_cmd sed
  require_cmd awk

  if [[ -z "$DEVICE_PATH" ]]; then
    choose_device_interactive
  fi

  if [[ ! -b "$DEVICE_PATH" ]]; then
    error "Device path is not a block device: $DEVICE_PATH"
    exit 1
  fi

  if ! is_removable_partition "$DEVICE_PATH"; then
    error "Refusing to continue. Device must be a removable partition (RM=1, TYPE=part)."
    error "Selected: $DEVICE_PATH"
    exit 1
  fi

  local size=""
  local mount_point_before=""
  local label_before=""
  size="$(lsblk -no SIZE "$DEVICE_PATH" 2>/dev/null | head -n1 | xargs || true)"
  mount_point_before="$(lsblk -no MOUNTPOINT "$DEVICE_PATH" 2>/dev/null | head -n1 | xargs || true)"
  label_before="$(lsblk -no LABEL "$DEVICE_PATH" 2>/dev/null | head -n1 | xargs || true)"

  warn "About to erase: $DEVICE_PATH"
  warn "Size: ${size:-unknown}"
  warn "Current mount: ${mount_point_before:-not-mounted}"
  warn "Current label: ${label_before:-none}"
  warn "All files on this selected partition will be permanently deleted."

  confirm_or_exit "Continue with format"
  confirm_format_word_or_exit

  log "Unmounting partition if currently mounted..."
  udisksctl unmount -b "$DEVICE_PATH" >/dev/null 2>&1 || true
  umount "$DEVICE_PATH" >/dev/null 2>&1 || true

  log "Formatting $DEVICE_PATH as FAT32/vfat with label '$BACKUP_LABEL'..."
  if ! format_partition "$DEVICE_PATH"; then
    error "Format command failed."
    exit 1
  fi

  log "Mounting formatted partition..."
  local mount_point=""
  mount_point="$(mount_partition "$DEVICE_PATH")"

  log "Creating backup directory layout..."
  mkdir -p "$mount_point/$BACKUP_ROOT_DIR/$BACKUP_ARCHIVE_DIR"
  mkdir -p "$mount_point/$BACKUP_ROOT_DIR/$BACKUP_MANIFEST_DIR"
  write_marker_file "$mount_point"

  sync

  log "Backup drive format completed successfully."
  log "Mounted at: $mount_point"
  log "Backup root: $mount_point/$BACKUP_ROOT_DIR"
  printf "\nDONE: Format Backup drive completed.\n"
}

main "$@"

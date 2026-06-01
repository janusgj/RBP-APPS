#!/usr/bin/env bash
set -euo pipefail

# Recover data-only from a full app backup archive into the current registered system.
# This preserves hardware-bound install/registration while restoring the SQLite data file.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARCHIVE_PATH=""
TARGET_DB=""
SD_MOUNT=""
FORCE=0

DB_CANDIDATE_NAMES=(
  "zero_pi_assistant.db"
  "pi_zero_assistant.db"
  "alamode_personal_assistant.db"
)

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
  $0 [options]

Options:
  --archive <path>     Use a specific backup tar.gz archive.
  --target-db <path>   Restore into this database path.
  --sd-mount <path>    Mounted backup drive root (example: /media/user/Backups).
  --force              Skip confirmation prompts.
  -h, --help           Show help.

Behavior:
  1) Select backup archive from Backups/archives.
  2) Extract DB file from archive.
  3) Validate DB with sqlite quick_check.
  4) Backup current DB and replace with recovered data.
EOF
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    error "Missing required command: $cmd"
    exit 1
  fi
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --archive)
        ARCHIVE_PATH="${2:-}"
        shift 2
        ;;
      --target-db)
        TARGET_DB="${2:-}"
        shift 2
        ;;
      --sd-mount)
        SD_MOUNT="${2:-}"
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

resolve_default_target_db() {
  local candidates=(
    "${SCRIPT_DIR}/zero_pi_assistant.db"
    "${SCRIPT_DIR}/pi_zero_assistant.db"
    "${SCRIPT_DIR}/alamode_personal_assistant.db"
    "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/zero_pi_assistant.db"
    "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/pi_zero_assistant.db"
    "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/alamode_personal_assistant.db"
  )

  local candidate
  for candidate in "${candidates[@]}"; do
    if [[ -f "$candidate" ]]; then
      printf "%s\n" "$candidate"
      return 0
    fi
  done

  printf "%s\n" "${SCRIPT_DIR}/zero_pi_assistant.db"
}

collect_mount_roots() {
  local roots=()

  if [[ -n "$SD_MOUNT" && -d "$SD_MOUNT" ]]; then
    roots+=("$SD_MOUNT")
  fi

  local media_root="/media/${USER}"
  local run_media_root="/run/media/${USER}"

  if [[ -d "$media_root" ]]; then
    while IFS= read -r p; do
      [[ -n "$p" ]] && roots+=("$p")
    done < <(find "$media_root" -mindepth 1 -maxdepth 1 -type d | sort)
  fi

  if [[ -d "$run_media_root" ]]; then
    while IFS= read -r p; do
      [[ -n "$p" ]] && roots+=("$p")
    done < <(find "$run_media_root" -mindepth 1 -maxdepth 1 -type d | sort)
  fi

  printf "%s\n" "${roots[@]}" | awk 'NF && !seen[$0]++'
}

choose_archive_interactive() {
  local archives=()
  local root=""

  while IFS= read -r root; do
    [[ -z "$root" ]] && continue
    local archive_dir="${root}/Backups/archives"
    if [[ -d "$archive_dir" ]]; then
      while IFS= read -r a; do
        [[ -n "$a" ]] && archives+=("$a")
      done < <(find "$archive_dir" -maxdepth 1 -type f -name "*_backup_*.tar.gz" | sort -r)
    fi
  done < <(collect_mount_roots)

  if [[ ${#archives[@]} -eq 0 ]]; then
    error "No backup archives found on mounted backup media."
    error "Expected path: <mount>/Backups/archives/*_backup_*.tar.gz"
    exit 1
  fi

  if [[ ${#archives[@]} -eq 1 ]]; then
    ARCHIVE_PATH="${archives[0]}"
    log "Selected archive: ${ARCHIVE_PATH}"
    return 0
  fi

  printf "Available backup archives:\n"
  local idx=1
  local item=""
  for item in "${archives[@]}"; do
    printf "  %d) %s\n" "$idx" "$item"
    idx=$((idx+1))
  done

  local pick=""
  read -r -p "Select archive number to restore data from: " pick
  if [[ ! "$pick" =~ ^[0-9]+$ ]] || (( pick < 1 || pick > ${#archives[@]} )); then
    error "Invalid archive selection."
    exit 1
  fi

  ARCHIVE_PATH="${archives[pick-1]}"
}

pick_db_member_from_archive() {
  local archive="$1"
  local target_basename="$2"
  local members=()
  local line=""

  while IFS= read -r line; do
    [[ -n "$line" ]] && members+=("$line")
  done < <(
    tar -tzf "$archive" | awk '
      /\/(zero_pi_assistant\.db|pi_zero_assistant\.db|alamode_personal_assistant\.db)$/ ||
      /^(zero_pi_assistant\.db|pi_zero_assistant\.db|alamode_personal_assistant\.db)$/ {print $0}
    '
  )

  if [[ ${#members[@]} -eq 0 ]]; then
    error "No supported DB file found in archive: $archive"
    exit 1
  fi

  local m=""
  for m in "${members[@]}"; do
    if [[ "$(basename "$m")" == "$target_basename" ]]; then
      printf "%s\n" "$m"
      return 0
    fi
  done

  printf "%s\n" "${members[0]}"
}

main() {
  parse_args "$@"

  require_cmd tar
  require_cmd sqlite3
  require_cmd sha256sum
  require_cmd find
  require_cmd awk

  if [[ -z "$TARGET_DB" ]]; then
    TARGET_DB="$(resolve_default_target_db)"
  fi

  if [[ -z "$ARCHIVE_PATH" ]]; then
    choose_archive_interactive
  fi

  if [[ ! -f "$ARCHIVE_PATH" ]]; then
    error "Archive not found: $ARCHIVE_PATH"
    exit 1
  fi

  mkdir -p "$(dirname "$TARGET_DB")"

  local target_basename
  target_basename="$(basename "$TARGET_DB")"

  local member
  member="$(pick_db_member_from_archive "$ARCHIVE_PATH" "$target_basename")"

  log "Archive: $ARCHIVE_PATH"
  log "Archive member: $member"
  log "Target DB: $TARGET_DB"

  confirm_or_exit "Restore DATA ONLY into this registered system"

  local tmpdir
  tmpdir="$(mktemp -d)"
  trap '[[ -n "${tmpdir:-}" ]] && rm -rf "${tmpdir}"' EXIT

  tar -xzf "$ARCHIVE_PATH" -C "$tmpdir" "$member"
  local extracted_db="${tmpdir}/${member}"
  if [[ ! -f "$extracted_db" ]]; then
    error "Extraction failed: $member"
    exit 1
  fi

  if [[ "$(sqlite3 "$extracted_db" 'PRAGMA quick_check;' 2>/dev/null || true)" != "ok" ]]; then
    error "Recovered DB failed sqlite quick_check."
    exit 1
  fi

  if [[ -f "$TARGET_DB" ]]; then
    local backup_path="${TARGET_DB}.pre_recovery_$(date +%Y%m%d_%H%M%S)"
    cp "$TARGET_DB" "$backup_path"
    log "Current DB backup created: $backup_path"
  else
    warn "Target DB does not exist yet. A new DB file will be created."
  fi

  cp "$extracted_db" "$TARGET_DB"
  chmod 600 "$TARGET_DB" 2>/dev/null || true

  if [[ "$(sqlite3 "$TARGET_DB" 'PRAGMA quick_check;' 2>/dev/null || true)" != "ok" ]]; then
    error "Post-restore quick_check failed on target DB."
    exit 1
  fi

  local logs_dir="${SCRIPT_DIR}/ship_records"
  mkdir -p "$logs_dir"
  local receipt="${logs_dir}/data_recovery_$(date +%Y%m%d_%H%M%S).log"
  {
    echo "archive=${ARCHIVE_PATH}"
    echo "archive_member=${member}"
    echo "target_db=${TARGET_DB}"
    echo "target_sha256=$(sha256sum "$TARGET_DB" | awk '{print $1}')"
    echo "recovered_at=$(date '+%Y-%m-%d %H:%M:%S %Z')"
    echo "operator=${USER}"
  } > "$receipt"

  sync
  log "Data recovery completed successfully."
  log "Receipt: $receipt"
  printf "\nDONE: Data-only recovery complete.\n"
}

main "$@"

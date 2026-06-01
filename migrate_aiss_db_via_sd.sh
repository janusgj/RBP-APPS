#!/usr/bin/env bash
set -euo pipefail

# Copy AISS SQLite DB to/from SD media with integrity checks.
# Usage examples:
#   Source Pi (export): ./migrate_aiss_db_via_sd.sh export --sd-mount /media/$USER/SDCARD
#   Target Pi (import): ./migrate_aiss_db_via_sd.sh import --sd-mount /media/$USER/SDCARD

MIGRATION_DIR_NAME="AISS_DB_MIGRATION"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

resolve_default_db() {
  local candidates=(
    "${SCRIPT_DIR}/zero_pi_assistant.db"
    "${SCRIPT_DIR}/pi_zero_assistant.db"
    "${SCRIPT_DIR}/alamode_personal_assistant.db"
    "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/zero_pi_assistant.db"
    "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/pi_zero_assistant.db"
  )
  local candidate
  for candidate in "${candidates[@]}"; do
    if [[ -f "$candidate" ]]; then
      printf "%s\n" "$candidate"
      return 0
    fi
  done

  # Keep a deterministic fallback for first-time environments.
  printf "%s\n" "/home/${USER}/AISS/Alamode/PI_Zero_Assistant/zero_pi_assistant.db"
}

DEFAULT_DB="$(resolve_default_db)"
MODE=""
SD_MOUNT=""
SOURCE_DB="${DEFAULT_DB}"
TARGET_DB="${DEFAULT_DB}"
FORCE=0
NO_BACKUP=0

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
  $0 export [options]
  $0 import [options]

Modes:
  export                  Copy source DB onto SD card payload folder
  import                  Copy DB from SD card payload folder into target path

Options:
  --sd-mount <path>       Mounted SD path (recommended). If omitted, auto-detect.
  --source-db <path>      Source DB path for export (default: ${DEFAULT_DB})
  --target-db <path>      Target DB path for import (default: ${DEFAULT_DB})
  --force                 Skip confirmation prompts
  --no-backup             Import only: do not backup existing target DB first
  -h, --help              Show this help

Payload layout on SD:
  <sd-mount>/${MIGRATION_DIR_NAME}/
    alamode_personal_assistant.db
    SHA256SUMS.txt
    MIGRATION_INFO.txt
EOF
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    error "Missing required command: $cmd"
    exit 1
  fi
}

confirm_or_exit() {
  local prompt="$1"
  if (( FORCE == 1 )); then
    return 0
  fi
  local answer=""
  read -r -p "${prompt} [y/N]: " answer
  if [[ ! "${answer}" =~ ^([yY]|yes|YES)$ ]]; then
    error "Aborted by operator."
    exit 1
  fi
}

require_finish_yes() {
  # Operator must explicitly confirm FINISH before the task exits.
  if (( FORCE == 1 )); then
    log "Operator selected: FINISH (auto-confirm due to --force)."
    return 0
  fi

  local answer=""
  while true; do
    read -r -p "FINISH migration task now? [y/N]: " answer
    case "${answer,,}" in
      y|yes)
        log "Operator selected: FINISH"
        return 0
        ;;
      n|no|"")
        warn "FINISH requires yes to complete this task."
        ;;
      *)
        warn "Invalid input. Type y to FINISH."
        ;;
    esac
  done
}

auto_detect_sd_mount() {
  # Prefer mounted removable partitions (rm=1), excluding rootfs mountpoints.
  local candidates=()
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    candidates+=("$line")
  done < <(lsblk -rpo NAME,TYPE,RM,MOUNTPOINT | awk '$2=="part" && $3=="1" && $4!="" {print $4}' | grep -Ev '^/$|^/boot$|^/boot/firmware$' | sort -u)

  if [[ ${#candidates[@]} -eq 0 ]]; then
    return 1
  fi

  if [[ ${#candidates[@]} -eq 1 ]]; then
    printf "%s\n" "${candidates[0]}"
    return 0
  fi

  warn "Multiple removable mounted targets detected:"
  local i=1
  local c
  for c in "${candidates[@]}"; do
    printf "  %d) %s\n" "$i" "$c" >&2
    i=$((i+1))
  done
  local pick=""
  read -r -p "Select SD mount number: " pick
  if [[ "$pick" =~ ^[0-9]+$ ]] && (( pick >= 1 && pick <= ${#candidates[@]} )); then
    printf "%s\n" "${candidates[pick-1]}"
    return 0
  fi
  return 1
}

parse_args() {
  if [[ $# -lt 1 ]]; then
    usage
    exit 1
  fi

  if [[ "$1" == "-h" || "$1" == "--help" ]]; then
    usage
    exit 0
  fi

  MODE="$1"
  shift

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --sd-mount)
        SD_MOUNT="$2"
        shift 2
        ;;
      --source-db)
        SOURCE_DB="$2"
        shift 2
        ;;
      --target-db)
        TARGET_DB="$2"
        shift 2
        ;;
      --force)
        FORCE=1
        shift
        ;;
      --no-backup)
        NO_BACKUP=1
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

  if [[ "$MODE" != "export" && "$MODE" != "import" ]]; then
    error "Mode must be 'export' or 'import'."
    usage
    exit 1
  fi
}

resolve_sd_mount() {
  if [[ -n "$SD_MOUNT" ]]; then
    if [[ ! -d "$SD_MOUNT" ]]; then
      error "SD mount path does not exist: $SD_MOUNT"
      exit 1
    fi
    return 0
  fi

  if ! SD_MOUNT="$(auto_detect_sd_mount)"; then
    error "Could not auto-detect a mounted removable SD path. Use --sd-mount <path>."
    exit 1
  fi
}

run_export() {
  require_cmd sqlite3
  require_cmd sha256sum

  if [[ ! -f "$SOURCE_DB" ]]; then
    error "Source DB not found: $SOURCE_DB"
    exit 1
  fi

  if [[ "$(sqlite3 "$SOURCE_DB" 'PRAGMA quick_check;' 2>/dev/null || true)" != "ok" ]]; then
    error "SQLite quick_check failed on source DB: $SOURCE_DB"
    exit 1
  fi

  resolve_sd_mount
  local payload_dir="$SD_MOUNT/$MIGRATION_DIR_NAME"
  mkdir -p "$payload_dir"

  if [[ ! -w "$payload_dir" ]]; then
    error "Payload directory is not writable: $payload_dir"
    exit 1
  fi

  local payload_db="$payload_dir/alamode_personal_assistant.db"
  cp "$SOURCE_DB" "$payload_db"

  (
    cd "$payload_dir"
    sha256sum "alamode_personal_assistant.db" > "SHA256SUMS.txt"
  )

  cat > "$payload_dir/MIGRATION_INFO.txt" <<EOF
created_at=$(date '+%Y-%m-%d %H:%M:%S %Z')
source_host=$(hostname)
source_db=${SOURCE_DB}
operator=${USER}
mode=export
EOF

  sync
  log "Export complete."
  log "Payload: $payload_dir"
}

run_import() {
  require_cmd sqlite3
  require_cmd sha256sum

  resolve_sd_mount
  local payload_dir="$SD_MOUNT/$MIGRATION_DIR_NAME"
  local payload_db="$payload_dir/alamode_personal_assistant.db"
  local checksum_file="$payload_dir/SHA256SUMS.txt"

  if [[ ! -d "$payload_dir" ]]; then
    error "Payload directory missing: $payload_dir"
    exit 1
  fi

  if [[ ! -f "$payload_db" ]]; then
    error "Payload DB missing: $payload_db"
    exit 1
  fi

  if [[ ! -f "$checksum_file" ]]; then
    error "Checksum file missing: $checksum_file"
    exit 1
  fi

  (
    cd "$payload_dir"
    sha256sum -c "SHA256SUMS.txt"
  )

  if [[ "$(sqlite3 "$payload_db" 'PRAGMA quick_check;' 2>/dev/null || true)" != "ok" ]]; then
    error "SQLite quick_check failed on payload DB: $payload_db"
    exit 1
  fi

  mkdir -p "$(dirname "$TARGET_DB")"

  if [[ -f "$TARGET_DB" && $NO_BACKUP -eq 0 ]]; then
    local backup_path="${TARGET_DB}.backup_$(date +%Y%m%d_%H%M%S)"
    cp "$TARGET_DB" "$backup_path"
    log "Backup created: $backup_path"
  fi

  confirm_or_exit "Import payload DB into target path: $TARGET_DB ?"

  cp "$payload_db" "$TARGET_DB"
  chmod 600 "$TARGET_DB" 2>/dev/null || true

  if [[ "$(sqlite3 "$TARGET_DB" 'PRAGMA quick_check;' 2>/dev/null || true)" != "ok" ]]; then
    error "SQLite quick_check failed after import: $TARGET_DB"
    exit 1
  fi

  sync
  log "Import complete."
  log "Target DB: $TARGET_DB"
}

main() {
  parse_args "$@"

  case "$MODE" in
    export)
      run_export
      ;;
    import)
      run_import
      ;;
  esac

  require_finish_yes
}

main "$@"

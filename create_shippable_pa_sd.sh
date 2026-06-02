#!/usr/bin/env bash

generate_pdf_record() {
  local serial_num="$1"
  local user="$2"
  local timestamp="$3"
  local version="$4"
  local image="$5"
  local elapsed="$6"
  local cost="$7"
  local app_title="$8"
  local build_profile="$9"
  local edition="${10}"
  local outdir="ship_records"
  local outfile="$outdir/alamode_ship_${serial_num}.pdf"
  mkdir -p "$outdir"
  apply_output_ownership "$outdir"
  python3 - <<PYEOF
import os
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
)
from reportlab.platypus import Image as RLImage

PAGE_W, PAGE_H = letter
SCRIPT_DIR = os.getcwd()
LOGO_PATH_CANDIDATES = [
  os.path.join(SCRIPT_DIR, "assets", "Janus-Logo.png"),
  os.path.join(os.path.dirname(SCRIPT_DIR), "assets", "Janus-Logo.png"),
]
LOGO_PATH = next((p for p in LOGO_PATH_CANDIDATES if os.path.exists(p)), LOGO_PATH_CANDIDATES[-1])

doc = SimpleDocTemplate(
    "${outfile}",
    pagesize=letter,
    leftMargin=0.75*inch,
    rightMargin=0.75*inch,
    topMargin=0.5*inch,
    bottomMargin=0.75*inch,
)
styles = getSampleStyleSheet()
elements = []

# ── Letterhead header row ────────────────────────────────────────────────────
addr_style = ParagraphStyle(
    "addr", parent=styles["Normal"],
    fontSize=9, leading=13, alignment=2  # right-align
)
company_block = Paragraph(
    "<b>AISS AI Support Services, LLC</b><br/>"
    "support@aiss-ai.com<br/>"
    "1-800-AISS-SYS<br/>"
    "Mon–Fri 8 AM–5 PM PST",
    addr_style,
)

if os.path.exists(LOGO_PATH):
    logo = RLImage(LOGO_PATH, width=0.8*inch, height=0.8*inch)
else:
    logo = Paragraph("<b>AISS</b>", styles["Title"])

header_table = Table(
  [[logo, company_block]],
  colWidths=[1.4*inch, PAGE_W - 0.75*inch - 0.75*inch - 1.4*inch],
)
header_table.setStyle(TableStyle([
    ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
    ("ALIGN",       (1, 0), (1, 0),   "RIGHT"),
    ("LEFTPADDING", (0, 0), (0, 0),   0),
    ("RIGHTPADDING",(1, 0), (1, 0),   0),
    ("TOPPADDING",  (0, 0), (-1, -1), 0),
    ("BOTTOMPADDING",(0,0), (-1, -1), 0),
]))
elements.append(header_table)
elements.append(Spacer(1, 0.12*inch))
elements.append(HRFlowable(width="100%", thickness=1.2, color=colors.HexColor("#333333")))
elements.append(Spacer(1, 0.18*inch))

# ── Document title ───────────────────────────────────────────────────────────
title_style = ParagraphStyle(
    "doctitle", parent=styles["Title"], fontSize=16, spaceAfter=6
)
elements.append(Paragraph("${app_title} - Shippable SD Record", title_style))
elements.append(Spacer(1, 0.2*inch))

# ── Record fields ────────────────────────────────────────────────────────────
field_style = ParagraphStyle(
    "field", parent=styles["Normal"], fontSize=10, leading=15
)
fields = [
    ("Serial Number",   "${serial_num}"),
    ("Created By",      "${user}"),
    ("Timestamp",       "${timestamp}"),
    ("SD Title",        "${app_title}"),
    ("Vertical Market Edition", "${edition}"),
    ("Build Profile",   "${build_profile}"),
    ("SD Version",      "${version}"),
    ("Image File",      "${image}"),
    ("Elapsed Time",    "${elapsed} seconds"),
    ("Labor Cost",      "\$${cost} USD @ \$${LABOR_RATE_PER_HOUR}/hr"),
]
for label, value in fields:
    elements.append(Paragraph(f"<b>{label}:</b>  {value}", field_style))
    elements.append(Spacer(1, 0.12*inch))

doc.build(elements)
PYEOF
  apply_output_ownership "$outfile"
  log "PDF record generated: $outfile"

  # Auto-print if a printer is available
  if command -v lp >/dev/null 2>&1; then
    local printer=""
    if command -v lpstat >/dev/null 2>&1; then
      printer="$(lpstat -d 2>/dev/null | awk -F': ' '/system default destination:/ {print $2; exit}')"
      if [[ -z "$printer" ]]; then
        printer="$(lpstat -p 2>/dev/null | awk '/^printer /{print $2}' | grep -E '^Brother_MFC_L2690DW_USB$' | head -n1)"
      fi
      if [[ -z "$printer" ]]; then
        printer="$(lpstat -p 2>/dev/null | awk '/^printer /{print $2}' | head -n1)"
      fi
    fi

    if [[ -n "$printer" ]]; then
      lp -d "$printer" "$outfile" && log "PDF sent to printer ($printer)." || warn "Print failed on $printer. PDF saved at $outfile"
    else
      lp "$outfile" && log "PDF sent to printer." || warn "Print failed. PDF saved at $outfile"
    fi
  elif command -v lpr >/dev/null 2>&1; then
    lpr "$outfile" && log "PDF sent to printer." || warn "Print failed. PDF saved at $outfile"
  else
    warn "No printer command found. PDF saved at $outfile — print manually."
  fi
}
set -euo pipefail

# Automates SD-card preparation flow for shipping Personal Assistant.

IMAGER_BIN="${IMAGER_BIN:-rpi-imager}"
SCRIPT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_ROOT}/.." && pwd)"
PA_APP_SRC_ROOT="${PA_APP_SRC_ROOT:-$SCRIPT_ROOT}"
ZERO_APP_SRC_ROOT="${ZERO_APP_SRC_ROOT:-$SCRIPT_ROOT}"
APP_USER="${APP_USER:-}"
OUTPUT_OWNER="${OUTPUT_OWNER:-${SUDO_USER:-$(logname 2>/dev/null || echo "")}}"
ALAMODE_VERSION=""
ALAMODE_IMAGE_PATH=""
LOG_TIMING=1
START_TIME=0
END_TIME=0
ELAPSED_SEC=0
ELAPSED_MS=0
LABOR_RATE_PER_HOUR=200
POLL_SECONDS="${POLL_SECONDS:-3}"
EXPECTED_CARD_GB="${EXPECTED_CARD_GB:-}"
DRY_RUN=0
STAGE_ONLY=1
TARGET_DISK=""
BUILD_PROFILE="zero2"
CLONE_RUNNING_SYSTEM=0
SOURCE_DISK=""
VERTICAL_MARKET_EDITION="${VERTICAL_MARKET_EDITION:-}"
MIGRATE_SOURCE_HOST=""
MIGRATE_SOURCE_USER=""
MIGRATE_SOURCE_DB=""

ACTIVE_APP_SRC_ROOT=""
ACTIVE_APP_HOME_REL=""
ACTIVE_APP_ENTRY=""
ACTIVE_APP_DB_NAME=""
ACTIVE_APP_SETTINGS_FILE=""
ACTIVE_LAUNCHER_NAME=""
ACTIVE_AUTOSTART_NAME=""
ACTIVE_APP_DISPLAY_NAME=""
ACTIVE_REQUIREMENTS_BOOT_FILE=""
ACTIVE_OWNER_REG_FILE_PRIMARY=""
ACTIVE_OWNER_REG_FILE_SECONDARY=""
ACTIVE_FIRSTBOOT_SCRIPT_NAME=""
ACTIVE_FIRSTBOOT_SERVICE_NAME=""
ACTIVE_FIRSTBOOT_STATUS_FILE=""
MOUNTED_BY_SCRIPT=0
SCRIPT_BOOT_MOUNT=""
SCRIPT_ROOT_MOUNT=""
ORIGINAL_ARGS=("$@")

log() {
  printf "[INFO] %s\n" "$*" >&2
}

warn() {
  printf "[WARN] %s\n" "$*" >&2
}

error() {
  printf "[ERROR] %s\n" "$*" >&2
}

get_epoch_ms() {
  # Prefer millisecond precision when supported; fall back to seconds*1000.
  local now_ms=""
  now_ms="$(date +%s%3N 2>/dev/null || true)"
  if [[ "$now_ms" =~ ^[0-9]{13}$ ]]; then
    printf "%s\n" "$now_ms"
  else
    printf "%s000\n" "$(date +%s)"
  fi
}

require_cmd() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    error "Missing required command: $cmd"
    exit 1
  fi
}

apply_output_ownership() {
  local target="$1"
  [[ -z "$target" ]] && return 0
  [[ "$EUID" -ne 0 ]] && return 0
  [[ -z "$OUTPUT_OWNER" ]] && return 0
  id -u "$OUTPUT_OWNER" >/dev/null 2>&1 || return 0

  if [[ -d "$target" ]]; then
    chown -R "$OUTPUT_OWNER:$OUTPUT_OWNER" "$target" 2>/dev/null || true
  else
    chown "$OUTPUT_OWNER:$OUTPUT_OWNER" "$target" 2>/dev/null || true
  fi
}

detect_target_app_user() {
  local root_mount="$1"
  local boot_mount="${2:-}"

  if [[ -n "${APP_USER:-}" ]]; then
    printf "%s\n" "$APP_USER"
    return 0
  fi

  # Fresh image runs can still show default user in /etc/passwd (e.g. pi),
  # while Raspberry Pi Imager provisions the real account via boot metadata.
  if [[ -n "$boot_mount" ]]; then
    local userconf_file=""
    if [[ -f "$boot_mount/userconf.txt" ]]; then
      userconf_file="$boot_mount/userconf.txt"
    elif [[ -f "$boot_mount/firmware/userconf.txt" ]]; then
      userconf_file="$boot_mount/firmware/userconf.txt"
    fi

    if [[ -n "$userconf_file" ]]; then
      # userconf.txt format: "username:hashed_password"
      local userconf_user=""
      userconf_user="$(awk -F: 'NF>0 {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $1); if ($1 != "") {print $1; exit}}' "$userconf_file" 2>/dev/null || true)"
      if [[ -n "$userconf_user" ]]; then
        printf "%s\n" "$userconf_user"
        return 0
      fi
    fi

    local cloudinit_file=""
    if [[ -f "$boot_mount/user-data" ]]; then
      cloudinit_file="$boot_mount/user-data"
    elif [[ -f "$boot_mount/firmware/user-data" ]]; then
      cloudinit_file="$boot_mount/firmware/user-data"
    fi

    if [[ -n "$cloudinit_file" ]]; then
      local cloudinit_user=""
      cloudinit_user="$(awk '
        BEGIN { in_users=0 }
        /^[[:space:]]*users:[[:space:]]*$/ { in_users=1; next }
        in_users && /^[^[:space:]-]/ { in_users=0 }
        in_users {
          line=$0
          sub(/[[:space:]]*#.*/, "", line)
          if (match(line, /^[[:space:]-]*name:[[:space:]]*[^[:space:]#]+/)) {
            val = substr(line, RSTART, RLENGTH)
            sub(/^[[:space:]-]*name:[[:space:]]*/, "", val)
            gsub(/^"|"$/, "", val)
            gsub(/^'\''|'\''$/, "", val)
            if (val != "" && val != "default") {
              print val
              exit
            }
          }
        }
      ' "$cloudinit_file" 2>/dev/null || true)"
      if [[ -n "$cloudinit_user" ]]; then
        printf "%s\n" "$cloudinit_user"
        return 0
      fi
    fi

    local firstrun_script=""
    if [[ -f "$boot_mount/firstrun.sh" ]]; then
      firstrun_script="$boot_mount/firstrun.sh"
    elif [[ -f "$boot_mount/firmware/firstrun.sh" ]]; then
      firstrun_script="$boot_mount/firmware/firstrun.sh"
    fi

    if [[ -n "$firstrun_script" ]]; then
      local firstrun_user=""
      firstrun_user="$(awk -F"'" '/userconf-pi\/userconf/ {print $2; exit}' "$firstrun_script" 2>/dev/null || true)"
      if [[ -z "$firstrun_user" ]]; then
        firstrun_user="$(awk -F'"' '/usermod -l / {print $2; exit}' "$firstrun_script" 2>/dev/null || true)"
      fi
      if [[ -n "$firstrun_user" ]]; then
        printf "%s\n" "$firstrun_user"
        return 0
      fi
    fi
  fi

  local passwd_file="$root_mount/etc/passwd"
  if [[ -f "$passwd_file" ]]; then
    local uid1000_user=""
    uid1000_user="$(awk -F: '$3==1000 {print $1; exit}' "$passwd_file" 2>/dev/null || true)"
    if [[ -n "$uid1000_user" ]]; then
      printf "%s\n" "$uid1000_user"
      return 0
    fi

    local default_user=""
    default_user="$(awk -F: '$1=="user" {print $1; exit}' "$passwd_file" 2>/dev/null || true)"
    if [[ -n "$default_user" ]]; then
      printf "%s\n" "$default_user"
      return 0
    fi
  fi

  if [[ -d "$root_mount/home" ]]; then
    local home_user=""
    home_user="$(find "$root_mount/home" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | awk '$1!="" && $1!="lost+found" {print; exit}')"
    if [[ -n "$home_user" ]]; then
      printf "%s\n" "$home_user"
      return 0
    fi
  fi

  return 1
}

print_versions_menu() {
  local i=1
  for v in "$@"; do
    printf "  %d) %s\n" "$i" "$v"
    i=$((i+1))
  done
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dry-run)
        DRY_RUN=1
        shift
        ;;
      --stage-only)
        STAGE_ONLY=1
        CLONE_RUNNING_SYSTEM=0
        shift
        ;;
      --no-stage-only)
        STAGE_ONLY=0
        CLONE_RUNNING_SYSTEM=0
        shift
        ;;
      --disk)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --disk"
          exit 1
        fi
        TARGET_DISK="$2"
        shift 2
        ;;
      --profile)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --profile"
          exit 1
        fi
        BUILD_PROFILE="${2,,}"
        shift 2
        ;;
      --version)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --version"
          exit 1
        fi
        ALAMODE_VERSION="$2"
        shift 2
        ;;
      --edition)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --edition"
          exit 1
        fi
        VERTICAL_MARKET_EDITION="$2"
        shift 2
        ;;
      --image)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --image"
          exit 1
        fi
        ALAMODE_IMAGE_PATH="$2"
        shift 2
        ;;
      --expected-gb)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --expected-gb"
          exit 1
        fi
        EXPECTED_CARD_GB="$2"
        shift 2
        ;;
      --migrate-from)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --migrate-from"
          exit 1
        fi
        MIGRATE_SOURCE_HOST="$2"
        shift 2
        ;;
      --migrate-user)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --migrate-user"
          exit 1
        fi
        MIGRATE_SOURCE_USER="$2"
        shift 2
        ;;
      --migrate-db)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --migrate-db"
          exit 1
        fi
        MIGRATE_SOURCE_DB="$2"
        shift 2
        ;;
      --clone-running-system)
        CLONE_RUNNING_SYSTEM=1
        STAGE_ONLY=0
        shift
        ;;
      --no-clone-running-system)
        CLONE_RUNNING_SYSTEM=0
        shift
        ;;
      --source-disk)
        if [[ $# -lt 2 ]]; then
          error "Missing value for --source-disk"
          exit 1
        fi
        SOURCE_DISK="$2"
        shift 2
        ;;
      -h|--help)
          cat <<'EOF'
Usage: create_shippable_pa_sd.sh [options]

Options:
  --dry-run            Validate SD detection and size checks only.
  --stage-only         Fast production mode (default): stage app onto a pre-imaged SD.
  --no-stage-only      Create a fresh image first, then stage the app payload.
  --disk <device>      Optional target disk (example: /dev/sdb). If omitted, auto-detect.
  --profile <name>     Build profile for staged runtime. Supported: standard, zero2, zero2-minimal-x, pi64.
  --edition <name>     Vertical market edition label for shipping records (example: Dental, Legal, Manufacturing).
  --expected-gb <n>    Expected SD card marketing size in GB (optional).
  --migrate-from <src> Optional migration source. Use host/IP for remote copy,
                       or use 'this'/'local' to migrate from this Pi.
  --migrate-user <u>   Source username for migration (default: APP_USER).
  --migrate-db <path>  Source DB path (default uses profile-specific app DB path).
  --clone-running-system
                       Raw-clone this running Pi's source disk to target SD card (slower).
  --no-clone-running-system
                       Disable clone mode and use legacy imaging/staging workflow.
  --source-disk <dev>  Optional source disk override for clone mode (example: /dev/mmcblk0).
        --version <ver>     Ignored in staging-only mode (kept for compatibility).
        --image <path>      Ignored in staging-only mode (kept for compatibility).
  -h, --help           Show this help.
EOF
        exit 0
        ;;
      *)
        error "Unknown option: $1"
        exit 1
        ;;
    esac
  done

  case "$BUILD_PROFILE" in
    standard|zero2|zero2-minimal-x|pi64)
      ;;
    *)
      error "Unsupported --profile: $BUILD_PROFILE (supported: standard, zero2, zero2-minimal-x, pi64)"
      exit 1
      ;;
  esac

  if (( CLONE_RUNNING_SYSTEM == 0 )) && [[ -n "$SOURCE_DISK" ]]; then
    error "--source-disk requires --clone-running-system"
    exit 1
  fi
}

get_parent_disk_for_path() {
  local path="$1"
  local source_dev=""
  local pkname=""

  source_dev="$(findmnt -n -o SOURCE "$path" 2>/dev/null || true)"
  if [[ -z "$source_dev" ]]; then
    return 1
  fi

  source_dev="$(readlink -f "$source_dev" 2>/dev/null || printf "%s" "$source_dev")"
  pkname="$(lsblk -ndo PKNAME "$source_dev" 2>/dev/null | head -n1 || true)"

  if [[ -n "$pkname" ]]; then
    printf "/dev/%s\n" "$pkname"
    return 0
  fi

  if [[ "$source_dev" =~ ^/dev/[a-z]+$ || "$source_dev" =~ ^/dev/mmcblk[0-9]+$ || "$source_dev" =~ ^/dev/nvme[0-9]+n[0-9]+$ ]]; then
    printf "%s\n" "$source_dev"
    return 0
  fi

  return 1
}

detect_clone_source_disk() {
  if [[ -n "$SOURCE_DISK" ]]; then
    printf "%s\n" "$SOURCE_DISK"
    return 0
  fi

  if get_parent_disk_for_path / >/dev/null 2>&1; then
    get_parent_disk_for_path /
    return 0
  fi

  return 1
}

verify_block_disk_device() {
  local disk="$1"
  [[ -b "$disk" ]] || return 1
  lsblk -dno NAME "$disk" >/dev/null 2>&1
}

clone_disk_raw() {
  local source_disk="$1"
  local target_disk="$2"

  require_cmd dd
  require_cmd sync
  require_cmd lsblk

  source_disk="$(readlink -f "$source_disk" 2>/dev/null || printf "%s" "$source_disk")"
  target_disk="$(readlink -f "$target_disk" 2>/dev/null || printf "%s" "$target_disk")"

  if [[ "$source_disk" == "$target_disk" ]]; then
    error "Source and target disks are the same device: $source_disk"
    exit 1
  fi

  if ! verify_block_disk_device "$source_disk"; then
    error "Clone source is not a valid block disk device: $source_disk"
    exit 1
  fi

  if ! verify_block_disk_device "$target_disk"; then
    error "Clone target is not a valid block disk device: $target_disk"
    exit 1
  fi

  local source_size target_size
  source_size="$(lsblk -bndo SIZE "$source_disk" | head -n1 | tr -d ' ')"
  target_size="$(lsblk -bndo SIZE "$target_disk" | head -n1 | tr -d ' ')"
  if [[ ! "$source_size" =~ ^[0-9]+$ || ! "$target_size" =~ ^[0-9]+$ ]]; then
    error "Unable to determine source/target disk sizes for clone validation."
    exit 1
  fi

  if (( target_size < source_size )); then
    error "Target disk is smaller than source disk."
    error "Source: $source_disk ($(numfmt --to=iec-i --suffix=B "$source_size"))"
    error "Target: $target_disk ($(numfmt --to=iec-i --suffix=B "$target_size"))"
    exit 1
  fi

  printf "\n"
  warn "CLONE MODE ACTIVE: target disk will be overwritten completely."
  warn "Source: $source_disk ($(numfmt --to=iec-i --suffix=B "$source_size"))"
  warn "Target: $target_disk ($(numfmt --to=iec-i --suffix=B "$target_size"))"
  read -r -p "Type CLONE to continue: " confirm_clone
  if [[ "$confirm_clone" != "CLONE" ]]; then
    error "Clone cancelled."
    exit 1
  fi

  unmount_all_partitions_for_disk "$target_disk" || true
  sync

  log "Starting raw clone. This can take a while..."
  dd if="$source_disk" of="$target_disk" bs=16M conv=fsync status=progress
  sync
  log "Raw clone finished successfully."
}

configure_active_app_profile() {
  case "$BUILD_PROFILE" in
    standard)
      ACTIVE_APP_SRC_ROOT="$PA_APP_SRC_ROOT"
      ACTIVE_APP_HOME_REL="AISS/Alamode"
      ACTIVE_APP_ENTRY="alamode_personal_assistant.py"
      ACTIVE_APP_DB_NAME="alamode_personal_assistant.db"
      ACTIVE_APP_SETTINGS_FILE="pa_app_settings.json"
      ACTIVE_LAUNCHER_NAME="alamode-launcher.sh"
      ACTIVE_AUTOSTART_NAME="alamode-assistant.desktop"
      ACTIVE_APP_DISPLAY_NAME="Personal Assistant"
      ACTIVE_REQUIREMENTS_BOOT_FILE="personal_assistant_requirements.txt"
      ACTIVE_OWNER_REG_FILE_PRIMARY="pa_owner_registration.json"
      ACTIVE_OWNER_REG_FILE_SECONDARY="owner_registration.json"
      ACTIVE_FIRSTBOOT_SCRIPT_NAME="personal_assistant_firstboot.sh"
      ACTIVE_FIRSTBOOT_SERVICE_NAME="personal-assistant-firstboot.service"
      ACTIVE_FIRSTBOOT_STATUS_FILE="personal_assistant_firstboot_status.txt"
      ;;
    zero2|zero2-minimal-x)
      ACTIVE_APP_SRC_ROOT="$ZERO_APP_SRC_ROOT"
      ACTIVE_APP_HOME_REL="AISS/PI_Zero_Assistant"
      ACTIVE_APP_ENTRY="pi_assistant.py"
      ACTIVE_APP_DB_NAME="pi_assistant.db"
      ACTIVE_APP_SETTINGS_FILE="zero_pi_settings.json"
      ACTIVE_LAUNCHER_NAME="zero-pi-launcher.sh"
      ACTIVE_AUTOSTART_NAME="zero-pi-assistant.desktop"
      ACTIVE_APP_DISPLAY_NAME="PI Assistant"
      ACTIVE_REQUIREMENTS_BOOT_FILE="personal_assistant_requirements.txt"
      ACTIVE_OWNER_REG_FILE_PRIMARY="zero_owner_registration.json"
      ACTIVE_OWNER_REG_FILE_SECONDARY="owner_registration.json"
      ACTIVE_FIRSTBOOT_SCRIPT_NAME="personal_assistant_firstboot.sh"
      ACTIVE_FIRSTBOOT_SERVICE_NAME="personal-assistant-firstboot.service"
      ACTIVE_FIRSTBOOT_STATUS_FILE="personal_assistant_firstboot_status.txt"
      ;;
    pi64)
      ACTIVE_APP_SRC_ROOT="$ZERO_APP_SRC_ROOT"
      ACTIVE_APP_HOME_REL="AISS/PI_Zero_Assistant"
      ACTIVE_APP_ENTRY="pi_assistant.py"
      ACTIVE_APP_DB_NAME="pi_assistant.db"
      ACTIVE_APP_SETTINGS_FILE="zero_pi_settings.json"
      ACTIVE_LAUNCHER_NAME="zero-pi-launcher.sh"
      ACTIVE_AUTOSTART_NAME="zero-pi-assistant.desktop"
      ACTIVE_APP_DISPLAY_NAME="PI Assistant 64-bit"
      ACTIVE_REQUIREMENTS_BOOT_FILE="personal_assistant_requirements.txt"
      ACTIVE_OWNER_REG_FILE_PRIMARY="zero_owner_registration.json"
      ACTIVE_OWNER_REG_FILE_SECONDARY="owner_registration.json"
      ACTIVE_FIRSTBOOT_SCRIPT_NAME="personal_assistant_firstboot.sh"
      ACTIVE_FIRSTBOOT_SERVICE_NAME="personal-assistant-firstboot.service"
      ACTIVE_FIRSTBOOT_STATUS_FILE="personal_assistant_firstboot_status.txt"
      ;;
  esac

  if [[ ! -d "$ACTIVE_APP_SRC_ROOT" ]]; then
    error "App source root not found for profile '$BUILD_PROFILE': $ACTIVE_APP_SRC_ROOT"
    error "Set the profile-specific source root env var (PA_APP_SRC_ROOT or ZERO_APP_SRC_ROOT) and retry."
    exit 1
  fi

  if [[ ! -f "$ACTIVE_APP_SRC_ROOT/$ACTIVE_APP_ENTRY" ]]; then
    error "App entry file missing for profile '$BUILD_PROFILE': $ACTIVE_APP_SRC_ROOT/$ACTIVE_APP_ENTRY"
    error "Zero and Personal Assistant are intentionally separate. Ensure the correct app exists in its own source root."
    exit 1
  fi
}

validate_migration_configuration() {
  # Migration is strictly opt-in via --migrate-from.
  if [[ -z "${MIGRATE_SOURCE_HOST:-}" ]]; then
    if [[ -n "${MIGRATE_SOURCE_USER:-}" || -n "${MIGRATE_SOURCE_DB:-}" ]]; then
      error "Migration options --migrate-user/--migrate-db were provided without --migrate-from."
      error "Either add --migrate-from <host|this> or remove migration options."
      exit 1
    fi
    return 0
  fi

  local source_mode="remote"
  case "${MIGRATE_SOURCE_HOST,,}" in
    this|local|self|localhost|127.0.0.1)
      source_mode="local"
      ;;
  esac

  local src_user="${MIGRATE_SOURCE_USER:-$APP_USER}"
  local src_db=""
  if [[ -n "${MIGRATE_SOURCE_DB:-}" ]]; then
    src_db="$MIGRATE_SOURCE_DB"
  elif [[ "$source_mode" == "local" ]]; then
    src_db="${ACTIVE_APP_SRC_ROOT}/${ACTIVE_APP_DB_NAME}"
  else
    src_db="/home/${src_user}/${ACTIVE_APP_HOME_REL}/${ACTIVE_APP_DB_NAME}"
  fi

  if [[ "$source_mode" == "local" ]]; then
    if [[ ! -f "$src_db" ]]; then
      error "Migration preflight failed: local source DB not found: $src_db"
      error "If migration is not intended, remove --migrate-from/--migrate-db options."
      exit 1
    fi
    log "Migration preflight passed (local): $src_db"
  else
    log "Migration preflight configured (remote): ${src_user}@${MIGRATE_SOURCE_HOST}:${src_db}"
  fi
}

announce_install_mode() {
  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    log "Install Mode: RAW CLONE (running system source disk -> target SD)."
    log "Expected Behavior: target SD should boot as a direct clone for release-flow testing."
    return 0
  fi

  if [[ -z "${MIGRATE_SOURCE_HOST:-}" ]]; then
    log "Install Mode: FRESH INSTALL (NO MIGRATION)"
    log "Expected Behavior: App starts as a new install and prompts for first-time registration."
    return 0
  fi

  local source_mode="remote"
  case "${MIGRATE_SOURCE_HOST,,}" in
    this|local|self|localhost|127.0.0.1)
      source_mode="local"
      ;;
  esac

  local src_user="${MIGRATE_SOURCE_USER:-$APP_USER}"
  local src_db=""
  if [[ -n "${MIGRATE_SOURCE_DB:-}" ]]; then
    src_db="$MIGRATE_SOURCE_DB"
  elif [[ "$source_mode" == "local" ]]; then
    src_db="${ACTIVE_APP_SRC_ROOT}/${ACTIVE_APP_DB_NAME}"
  else
    src_db="/home/${src_user}/${ACTIVE_APP_HOME_REL}/${ACTIVE_APP_DB_NAME}"
  fi

  log "Install Mode: MIGRATION ENABLED"
  if [[ "$source_mode" == "local" ]]; then
    log "Migration Source: local DB path $src_db"
  else
    log "Migration Source: remote ${src_user}@${MIGRATE_SOURCE_HOST}:${src_db}"
  fi
  log "Expected Behavior: App includes migrated approved data; registration binding still enforced by app policy."
}

migrate_source_data_into_staged_db() {
  local root_mount="$1"

  if [[ -z "${MIGRATE_SOURCE_HOST:-}" ]]; then
    return 0
  fi

  require_cmd sqlite3
  require_cmd mktemp

  local src_user="${MIGRATE_SOURCE_USER:-$APP_USER}"
  local src_ref=""
  local source_mode="remote"
  case "${MIGRATE_SOURCE_HOST,,}" in
    this|local|self|localhost|127.0.0.1)
      source_mode="local"
      ;;
    *)
      source_mode="remote"
      require_cmd scp
      ;;
  esac
  local src_db=""
  if [[ -n "${MIGRATE_SOURCE_DB:-}" ]]; then
    src_db="$MIGRATE_SOURCE_DB"
  elif [[ "$source_mode" == "local" ]]; then
    src_db="${ACTIVE_APP_SRC_ROOT}/${ACTIVE_APP_DB_NAME}"
  else
    src_db="/home/${src_user}/${ACTIVE_APP_HOME_REL}/${ACTIVE_APP_DB_NAME}"
  fi

  if [[ "$source_mode" == "local" ]]; then
    src_ref="$src_db"
  else
    src_ref="${src_user}@${MIGRATE_SOURCE_HOST}:${src_db}"
  fi

  local staged_db="${root_mount}/home/${APP_USER}/${ACTIVE_APP_HOME_REL}/${ACTIVE_APP_DB_NAME}"
  local tmp_source_db=""
  local cleanup_needed=0

  tmp_source_db="$(mktemp /tmp/alamode_migrate_src_XXXXXX.db)"
  cleanup_needed=1

  log "Migration requested. Source (${source_mode}): ${src_ref}"
  if [[ "$source_mode" == "local" ]]; then
    if [[ ! -f "$src_ref" ]]; then
      error "Local migration DB not found: ${src_ref}"
      [[ $cleanup_needed -eq 1 ]] && rm -f "$tmp_source_db"
      exit 1
    fi
    if ! cp "$src_ref" "$tmp_source_db"; then
      error "Failed to copy local source DB from ${src_ref}"
      [[ $cleanup_needed -eq 1 ]] && rm -f "$tmp_source_db"
      exit 1
    fi
  else
    if ! scp -q "$src_ref" "$tmp_source_db"; then
      error "Failed to fetch source DB from ${src_ref}"
      [[ $cleanup_needed -eq 1 ]] && rm -f "$tmp_source_db"
      exit 1
    fi
  fi

  mkdir -p "$(dirname "$staged_db")"
  cp "$tmp_source_db" "$staged_db"

  local keep_tables=(
    state
    qualifiers
    peo_type peo_cat peo_state
    pla_type pla_cat pla_state
    ite_type ite_cat
    peo pla ite
    planning_items planning_item_people task_time_log
    notes_ledger
    money_transactions money_account_balances money_to_coa_postings
    ledger_entries ledger_entry_audit_log ledger_entry_coa_assignments
    billable_targets billable_time_entries
    p_coa q_coa q_coa_classes q_status
  )

  mapfile -t existing_tables < <(sqlite3 "$staged_db" "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;")

  local trim_sql
  trim_sql="$(mktemp /tmp/alamode_migrate_trim_XXXXXX.sql)"
  {
    echo "PRAGMA foreign_keys=OFF;"
    echo "BEGIN;"
    local t keep
    for t in "${existing_tables[@]}"; do
      keep=0
      local k
      for k in "${keep_tables[@]}"; do
        if [[ "$t" == "$k" ]]; then
          keep=1
          break
        fi
      done
      if (( keep == 0 )); then
        printf 'DELETE FROM "%s";\n' "$t"
      fi
    done
    echo "COMMIT;"
  } > "$trim_sql"

  sqlite3 "$staged_db" < "$trim_sql"

  rm -f "$trim_sql"
  [[ $cleanup_needed -eq 1 ]] && rm -f "$tmp_source_db"

  apply_output_ownership "$staged_db"
  log "Migration complete. Approved data tables copied into staged SD image."
}

auto_mount_partitions() {
  local disk="$1"
  local part fstype target

  while IFS= read -r part; do
    [[ -z "$part" ]] && continue

    if lsblk -rpo MOUNTPOINT "$part" | awk 'NR==1 {next} $1!="" {found=1} END {exit(found?0:1)}'; then
      continue
    fi

    fstype="$(lsblk -ndo FSTYPE "$part" | head -n 1)"
    case "$fstype" in
      vfat|fat|fat32)
        target="/mnt/personal_assistant_sd_boot"
        ;;
      ext4)
        target="/mnt/personal_assistant_sd_root"
        ;;
      *)
        continue
        ;;
    esac

    mkdir -p "$target"
    if mount "$part" "$target"; then
      MOUNTED_BY_SCRIPT=1
      if [[ "$target" == "/mnt/personal_assistant_sd_boot" ]]; then
        SCRIPT_BOOT_MOUNT="$target"
      fi
      if [[ "$target" == "/mnt/personal_assistant_sd_root" ]]; then
        SCRIPT_ROOT_MOUNT="$target"
      fi
      log "Mounted $part to $target"
    fi
  done < <(lsblk -rpo NAME,TYPE "$disk" | awk '$2=="part" {print $1}')
}

detect_or_mount_partitions() {
  local disk="$1"
  local boot_mount=""
  local root_mount=""
  local attempts=0

  while (( attempts < 20 )); do
    if boot_mount="$(detect_boot_mount "$disk" 2>/dev/null)" && root_mount="$(detect_root_mount "$disk" 2>/dev/null)"; then
      printf "%s|%s\n" "$boot_mount" "$root_mount"
      return 0
    fi

    auto_mount_partitions "$disk"
    if boot_mount="$(detect_boot_mount "$disk" 2>/dev/null)" && root_mount="$(detect_root_mount "$disk" 2>/dev/null)"; then
      printf "%s|%s\n" "$boot_mount" "$root_mount"
      return 0
    fi

    attempts=$((attempts + 1))
    sleep "$POLL_SECONDS"
  done

  return 1
}

find_usb_sd_disks() {
  # Ignore zero-byte USB reader stubs (common when no media is present).
  lsblk -brpo NAME,TYPE,TRAN,RM,SIZE | awk '$2=="disk" && $3=="usb" && $4=="1" && $5>0 {print $1}'
}

get_disk_size_bytes() {
  local disk="$1"
  lsblk -bndo SIZE "$disk" | head -n 1
}

verify_expected_card_size() {
  local disk="$1"
  local size_bytes=""
  size_bytes="$(get_disk_size_bytes "$disk" 2>/dev/null || true)"

  if [[ -z "$size_bytes" || ! "$size_bytes" =~ ^[0-9]+$ ]]; then
    warn "Could not read card size for $disk. Continuing."
    return 0
  fi

  if [[ -z "$EXPECTED_CARD_GB" ]]; then
    log "No expected card size set. Detected card size: $(numfmt --to=iec-i --suffix=B "$size_bytes")."
    return 0
  fi

  local expected_bytes=$((EXPECTED_CARD_GB * 1000 * 1000 * 1000))
  local tolerance_bytes=$((3 * 1000 * 1000 * 1000))
  local min_bytes=$((expected_bytes - tolerance_bytes))
  local max_bytes=$((expected_bytes + tolerance_bytes))

  if (( size_bytes < min_bytes || size_bytes > max_bytes )); then
    warn "Detected card size $(numfmt --to=iec-i --suffix=B "$size_bytes") is outside expected ${EXPECTED_CARD_GB}GB range."
    read -r -p "Continue anyway? [y/n]: " answer
    if [[ ! "$answer" =~ ^([yY]|yes|YES)$ ]]; then
      error "Aborted by user due to unexpected card size."
      exit 1
    fi
  else
    log "Card size check passed: $(numfmt --to=iec-i --suffix=B "$size_bytes") (expected ~${EXPECTED_CARD_GB}GB)."
  fi
}

disk_has_mounted_partitions() {
  local disk="$1"
  lsblk -rpo MOUNTPOINT "$disk" | awk 'NR>1 && $1!="" {found=1} END {exit(found?0:1)}'
}

choose_verified_disk() {
  local disks=()
  mapfile -t disks < <(find_usb_sd_disks)

  if [[ ${#disks[@]} -eq 0 ]]; then
    return 1
  fi

  local mounted=()
  local unmounted=()
  local d
  for d in "${disks[@]}"; do
    if disk_has_mounted_partitions "$d"; then
      mounted+=("$d")
    else
      unmounted+=("$d")
    fi
  done

  # Prefer mounted media (more confidence), but allow unmounted removable disks too.
  if [[ ${#mounted[@]} -eq 1 ]]; then
    printf "%s\n" "${mounted[0]}"
    return 0
  fi

  if [[ ${#mounted[@]} -eq 0 && ${#unmounted[@]} -eq 1 ]]; then
    printf "%s\n" "${unmounted[0]}"
    return 0
  fi

  local candidates=()
  if [[ ${#mounted[@]} -gt 0 ]]; then
    candidates=("${mounted[@]}")
    if [[ ${#unmounted[@]} -gt 0 ]]; then
      candidates+=("${unmounted[@]}")
    fi
    log "Multiple USB removable disks detected (mounted preferred):"
  else
    candidates=("${unmounted[@]}")
    log "Multiple USB removable disks detected:"
  fi

  local i=1
  for d in "${candidates[@]}"; do
    printf "  %d) %s\n" "$i" "$d" >&2
    i=$((i + 1))
  done
  read -r -p "Select target disk number: " pick
  if [[ "$pick" =~ ^[0-9]+$ ]] && (( pick >= 1 && pick <= ${#candidates[@]} )); then
    printf "%s\n" "${candidates[pick-1]}"
    return 0
  fi

  return 1
}

wait_for_mounted_sd_card() {
  local disk=""
  log "Checking for a removable microSD card on USB..."

  while true; do
    if disk="$(choose_verified_disk)"; then
      log "Verified SD card target on: $disk"
      printf "%s\n" "$disk"
      return 0
    fi

    warn "No removable USB SD card detected. Insert card/reader and try again."
    read -r -p "Press Enter to re-check (or Ctrl+C to abort)... " _
  done
}

launch_imager_and_wait() {
  local disk="$1"
  log "Launching Raspberry Pi Imager. Target disk identified as: $disk"
  "$IMAGER_BIN" &
  local imager_pid=$!

  log "Complete imaging in Raspberry Pi Imager, then click FINISH."
  wait "$imager_pid"
  log "Raspberry Pi Imager has exited."

  while true; do
    read -r -p "Confirm you clicked FINISH in Imager [y/n]: " done_answer
    case "$done_answer" in
      y|Y|yes|YES) return 0 ;;
      n|N|no|NO) warn "Please click FINISH in Imager, then return here." ;;
      *) warn "Please answer y or n." ;;
    esac
  done
}

get_partition_mountpoints() {
  local disk="$1"
  lsblk -rpo NAME,TYPE,MOUNTPOINT "$disk" | awk '$2=="part" && $3!="" {print $1 "|" $3}'
}

detect_boot_mount() {
  local disk="$1"
  local line part mnt
  while IFS= read -r line; do
    part="${line%%|*}"
    mnt="${line#*|}"
    if [[ -f "$mnt/cmdline.txt" ]] || [[ -f "$mnt/config.txt" ]] || [[ -d "$mnt/overlays" ]]; then
      printf "%s\n" "$mnt"
      return 0
    fi
  done < <(get_partition_mountpoints "$disk")
  return 1
}

detect_root_mount() {
  local disk="$1"
  local line part mnt
  while IFS= read -r line; do
    part="${line%%|*}"
    mnt="${line#*|}"
    if [[ -f "$mnt/etc/os-release" ]]; then
      printf "%s\n" "$mnt"
      return 0
    fi
  done < <(get_partition_mountpoints "$disk")
  return 1
}

unmount_all_partitions_for_disk() {
  local disk="$1"
  local part mnt line
  local had_failure=0

  while IFS= read -r line; do
    part="${line%%|*}"
    mnt="${line#*|}"
    [[ -z "$part" || -z "$mnt" ]] && continue

    # Prefer desktop-aware unmount first so GUI session state stays in sync.
    if command -v udisksctl >/dev/null 2>&1 && udisksctl unmount -b "$part" >/dev/null 2>&1; then
      log "Unmounted $part via udisksctl"
      continue
    fi

    if umount "$part" 2>/dev/null; then
      log "Unmounted $part"
      continue
    fi

    warn "Could not unmount $part ($mnt)"
    had_failure=1
  done < <(lsblk -rpo NAME,MOUNTPOINT "$disk" | awk 'NR>1 && $1 ~ /^\/dev\// && $2!="" {print $1 "|" $2}')

  return "$had_failure"
}

write_firstboot_payload() {
  local boot_mount="$1"
  local root_mount="$2"

  if [[ ! -w "$root_mount" ]]; then
    error "Root partition not writable: $root_mount"
    error "Re-run with sudo so files can be staged on the card."
    exit 1
  fi

  mkdir -p "$root_mount/usr/local/bin"
  mkdir -p "$root_mount/etc/systemd/system"
  mkdir -p "$root_mount/etc/systemd/system/multi-user.target.wants"

  cat > "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail

LOG_FILE="/var/log/personal_assistant_firstboot.log"
APP_DIR="/home/__APP_USER__/__APP_HOME_REL__"
APP_DB="$APP_DIR/__APP_DB_NAME__"
  BUILD_PROFILE="__BUILD_PROFILE__"
exec > >(tee -a "$LOG_FILE") 2>&1

STATUS_FILE="/boot/firmware/__FIRSTBOOT_STATUS_FILE__"
if [[ ! -d /boot/firmware ]]; then
  STATUS_FILE="/boot/__FIRSTBOOT_STATUS_FILE__"
fi

mark_status() {
  local msg="$1"
  printf "%s %s\n" "$(date '+%Y-%m-%d %H:%M:%S')" "$msg" >> "$STATUS_FILE" 2>/dev/null || true
}

disable_firstboot_service() {
  systemctl disable __FIRSTBOOT_SERVICE_NAME__ || true
  rm -f /etc/systemd/system/multi-user.target.wants/__FIRSTBOOT_SERVICE_NAME__
}

on_error() {
  local line_no="$1"
  echo "ERROR: first-boot setup failed at line ${line_no}."
  mark_status "FAILED at line ${line_no}"
}

trap 'on_error "$LINENO"' ERR
trap 'disable_firstboot_service' EXIT

echo "Starting __APP_DISPLAY_NAME__ first-boot setup..."
mark_status "START"
export DEBIAN_FRONTEND=noninteractive

mark_status "APT_UPDATE"
apt-get -o Acquire::Retries=3 update
mark_status "APT_INSTALL"
apt-get install -y \
  python3 \
  python3-pip \
  python3-venv \
  python3-tk \
  sqlite3 \
  git \
  xdg-utils

if [[ "$BUILD_PROFILE" == "zero2" || "$BUILD_PROFILE" == "zero2-minimal-x" || "$BUILD_PROFILE" == "pi64" ]]; then
  mark_status "ZERO2_FEATHERPAD_INSTALL"
  editor_choice=""
  if ! command -v featherpad >/dev/null 2>&1; then
    if apt-get install -y featherpad; then
      mark_status "ZERO2_FEATHERPAD_OK"
      editor_choice="featherpad"
    else
      if apt-get install -y mousepad; then
        mark_status "ZERO2_EDITOR_MOUSEPAD_OK"
        editor_choice="mousepad"
        echo "WARNING: Featherpad install failed; using Mousepad as notes editor fallback."
      else
        mark_status "ZERO2_EDITOR_MISSING"
        echo "WARNING: No GUI text editor installed (featherpad/mousepad unavailable)."
      fi
    fi
  else
    mark_status "ZERO2_FEATHERPAD_OK"
    editor_choice="featherpad"
  fi
  mark_status "ZERO2_EDITOR_PREF ${editor_choice:-none}"

  mark_status "ZERO2_EMAIL_CLIENT_INSTALL"
  email_client_choice=""
  if command -v claws-mail >/dev/null 2>&1; then
    email_client_choice="claws-mail"
    mark_status "ZERO2_EMAIL_CLIENT_OK ${email_client_choice}"
  elif apt-get install -y claws-mail; then
    email_client_choice="claws-mail"
    mark_status "ZERO2_EMAIL_CLIENT_OK ${email_client_choice}"
  elif apt-get install -y thunderbird; then
    email_client_choice="thunderbird"
    mark_status "ZERO2_EMAIL_CLIENT_OK ${email_client_choice}"
    echo "WARNING: Claws Mail unavailable; using Thunderbird as email client fallback."
  else
    mark_status "ZERO2_EMAIL_CLIENT_MISSING"
    echo "WARNING: No GUI email client installed (claws-mail/thunderbird unavailable)."
  fi

  mark_status "ZERO2_BROWSER_INSTALL"
  if ! command -v epiphany-browser >/dev/null 2>&1; then
    apt-get install -y epiphany-browser || true
  fi
fi

if [[ "$BUILD_PROFILE" == "zero2-minimal-x" ]]; then
  mark_status "ZERO2_MINIMAL_X_INSTALL"
  apt-get install -y --no-install-recommends \
    xserver-xorg \
    xinit \
    openbox \
    xauth \
    x11-xserver-utils \
    dbus-x11
  systemctl disable lightdm.service 2>/dev/null || true
fi

if [[ -f /boot/firmware/__REQUIREMENTS_BOOT_FILE__ ]]; then
  mark_status "PIP_INSTALL /boot/firmware/__REQUIREMENTS_BOOT_FILE__"
  pip3 install -r /boot/firmware/__REQUIREMENTS_BOOT_FILE__
elif [[ -f /boot/__REQUIREMENTS_BOOT_FILE__ ]]; then
  mark_status "PIP_INSTALL /boot/__REQUIREMENTS_BOOT_FILE__"
  pip3 install -r /boot/__REQUIREMENTS_BOOT_FILE__
fi

if [[ ! -f "$APP_DIR/__APP_ENTRY__" ]]; then
  echo "ERROR: App payload missing: $APP_DIR/__APP_ENTRY__"
  exit 1
fi

python3 -m py_compile "$APP_DIR/__APP_ENTRY__"
echo "App dependency/syntax sanity check passed."
mark_status "PY_COMPILE_OK"

if [[ "$BUILD_PROFILE" == "zero2" || "$BUILD_PROFILE" == "zero2-minimal-x" || "$BUILD_PROFILE" == "pi64" ]]; then
  preferred_browser="epiphany"
  if command -v epiphany-browser >/dev/null 2>&1; then
    mark_status "ZERO2_EPIPHANY_OK"
  else
    mark_status "ZERO2_EPIPHANY_MISSING"
    preferred_browser="default"
    echo "WARNING: Epiphany not available; falling back to ${preferred_browser} browser preference."
  fi

  mark_status "ZERO2_BROWSER_PREF ${preferred_browser}"
  python3 - "$APP_DIR/__APP_SETTINGS_FILE__" "$preferred_browser" <<'PY'
import json
import os
import sys

settings_path = sys.argv[1]
preferred_browser = sys.argv[2]

payload = {
  "auto_open_email_on_login": False,
    "preferred_web_browser": preferred_browser,
}

if os.path.exists(settings_path):
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            payload.update(data)
            payload["preferred_web_browser"] = preferred_browser
            payload["auto_open_email_on_login"] = bool(payload.get("auto_open_email_on_login", False))
    except Exception:
        pass

with open(settings_path, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
PY
fi

# Enforce clean customer state on every shipped install.
rm -f "$APP_DIR/__OWNER_REG_FILE_PRIMARY__" "$APP_DIR/__OWNER_REG_FILE_SECONDARY__"

if [[ -f "$APP_DB" ]]; then
  for tbl in peo pla ite; do
    if sqlite3 "$APP_DB" "SELECT 1 FROM sqlite_master WHERE type='table' AND name='${tbl}'" | grep -q 1; then
      sqlite3 "$APP_DB" "DELETE FROM ${tbl};"
    fi
  done
fi

chown -R __APP_USER__:__APP_USER__ "$APP_DIR" || true
if [[ "$BUILD_PROFILE" == "zero2-minimal-x" ]]; then
  chown __APP_USER__:__APP_USER__ \
    "/home/__APP_USER__/.xinitrc" \
    "/home/__APP_USER__/.bash_profile" 2>/dev/null || true
fi

echo "__APP_DISPLAY_NAME__ first-boot setup complete."
mark_status "COMPLETE"
EOF
  sed -i "s|__APP_USER__|$APP_USER|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__BUILD_PROFILE__|$BUILD_PROFILE|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__APP_HOME_REL__|$ACTIVE_APP_HOME_REL|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__APP_DB_NAME__|$ACTIVE_APP_DB_NAME|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__APP_ENTRY__|$ACTIVE_APP_ENTRY|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__APP_SETTINGS_FILE__|$ACTIVE_APP_SETTINGS_FILE|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__APP_DISPLAY_NAME__|$ACTIVE_APP_DISPLAY_NAME|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__REQUIREMENTS_BOOT_FILE__|$ACTIVE_REQUIREMENTS_BOOT_FILE|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__OWNER_REG_FILE_PRIMARY__|$ACTIVE_OWNER_REG_FILE_PRIMARY|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__OWNER_REG_FILE_SECONDARY__|$ACTIVE_OWNER_REG_FILE_SECONDARY|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__FIRSTBOOT_STATUS_FILE__|$ACTIVE_FIRSTBOOT_STATUS_FILE|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  sed -i "s|__FIRSTBOOT_SERVICE_NAME__|$ACTIVE_FIRSTBOOT_SERVICE_NAME|g" "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"
  chmod +x "$root_mount/usr/local/bin/$ACTIVE_FIRSTBOOT_SCRIPT_NAME"

  cat > "$root_mount/etc/systemd/system/$ACTIVE_FIRSTBOOT_SERVICE_NAME" <<'EOF'
[Unit]
Description=Install __APP_DISPLAY_NAME__ dependencies on first boot
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/__FIRSTBOOT_SCRIPT_NAME__

[Install]
WantedBy=multi-user.target
EOF
  sed -i "s|__APP_DISPLAY_NAME__|$ACTIVE_APP_DISPLAY_NAME|g" "$root_mount/etc/systemd/system/$ACTIVE_FIRSTBOOT_SERVICE_NAME"
  sed -i "s|__FIRSTBOOT_SCRIPT_NAME__|$ACTIVE_FIRSTBOOT_SCRIPT_NAME|g" "$root_mount/etc/systemd/system/$ACTIVE_FIRSTBOOT_SERVICE_NAME"

  ln -sf "../$ACTIVE_FIRSTBOOT_SERVICE_NAME" \
    "$root_mount/etc/systemd/system/multi-user.target.wants/$ACTIVE_FIRSTBOOT_SERVICE_NAME"

  local src_requirements=""
  if [[ -f "$ACTIVE_APP_SRC_ROOT/requirements-pi.txt" ]]; then
    src_requirements="$ACTIVE_APP_SRC_ROOT/requirements-pi.txt"
  elif [[ -f "$ACTIVE_APP_SRC_ROOT/requirements.txt" ]]; then
    src_requirements="$ACTIVE_APP_SRC_ROOT/requirements.txt"
  fi

  if [[ -n "$src_requirements" ]]; then
    cp "$src_requirements" "$boot_mount/$ACTIVE_REQUIREMENTS_BOOT_FILE"
    log "Staged requirements from $(basename "$src_requirements")"
  else
    cat > "$boot_mount/$ACTIVE_REQUIREMENTS_BOOT_FILE" <<'EOF'
# No external Python requirements file was found in source app root.
# Add package pins here if/when external dependencies are introduced.
EOF
    log "No requirements file found in source app root; staged minimal placeholder."
  fi
}

stage_app_payload() {
  local root_mount="$1"
  local app_dst="${root_mount}/home/${APP_USER}/${ACTIVE_APP_HOME_REL}"
  local inactive_app_home_rel=""
  local inactive_launcher_name=""
  local inactive_autostart_name=""
  local launcher_path="${root_mount}/usr/local/bin/${ACTIVE_LAUNCHER_NAME}"
  local autostart_dir="${root_mount}/home/${APP_USER}/.config/autostart"
  local applications_dir="${root_mount}/home/${APP_USER}/.local/share/applications"
  local desktop_dir="${root_mount}/home/${APP_USER}/Desktop"
  local user_home="${root_mount}/home/${APP_USER}"
  local browser_pref="auto"
  local auto_email_on_login="false"

  if [[ "$BUILD_PROFILE" == "zero2" || "$BUILD_PROFILE" == "zero2-minimal-x" || "$BUILD_PROFILE" == "pi64" ]]; then
    browser_pref="epiphany"
  fi

  if [[ "$BUILD_PROFILE" == "standard" ]]; then
    inactive_app_home_rel="AISS/PI_Zero_Assistant"
    inactive_launcher_name="zero-pi-launcher.sh"
    inactive_autostart_name="zero-pi-assistant.desktop"
  else
    inactive_app_home_rel="AISS/Alamode"
    inactive_launcher_name="alamode-launcher.sh"
    inactive_autostart_name="alamode-assistant.desktop"
  fi

  # Ensure only one profile is bootable on the target image.
  rm -rf "${root_mount}/home/${APP_USER}/${inactive_app_home_rel}"
  rm -f "${root_mount}/usr/local/bin/${inactive_launcher_name}"
  rm -f "${root_mount}/home/${APP_USER}/.config/autostart/${inactive_autostart_name}"

  mkdir -p "$(dirname "$app_dst")"

  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete --delete-excluded \
      --exclude '.venv' \
      --exclude '__pycache__' \
      --exclude '*.pyc' \
      --exclude '*.pyo' \
      --exclude '*.db' \
      --exclude '*.sqlite' \
      --exclude '*.sqlite3' \
      --exclude "$ACTIVE_APP_SETTINGS_FILE" \
      --exclude "$ACTIVE_OWNER_REG_FILE_PRIMARY" \
      --exclude "$ACTIVE_OWNER_REG_FILE_SECONDARY" \
      --exclude 'pa_app_settings.json' \
      --exclude 'zero_pi_settings.json' \
      --exclude 'pa_owner_registration.json' \
      --exclude 'zero_owner_registration.json' \
      --exclude 'owner_registration.json' \
      --exclude '.git' \
      --exclude 'ship_records' \
      "${ACTIVE_APP_SRC_ROOT}/" "${app_dst}/"
  else
    rm -rf "$app_dst"
    mkdir -p "$app_dst"
    shopt -s dotglob nullglob
    cp -a "${ACTIVE_APP_SRC_ROOT}/." "$app_dst/"
    shopt -u dotglob nullglob
     rm -rf "$app_dst/.venv" "$app_dst/__pycache__" "$app_dst/ship_records" "$app_dst/.git"
     rm -f "$app_dst"/*.pyc "$app_dst"/*.pyo "$app_dst"/*.db "$app_dst"/*.sqlite "$app_dst"/*.sqlite3
      rm -f "$app_dst/$ACTIVE_APP_SETTINGS_FILE"
     rm -f "$app_dst/$ACTIVE_OWNER_REG_FILE_PRIMARY" "$app_dst/$ACTIVE_OWNER_REG_FILE_SECONDARY"
  fi

  if [[ -d "$PROJECT_ROOT/assets" ]]; then
    mkdir -p "$app_dst/assets"
    if command -v rsync >/dev/null 2>&1; then
      rsync -a --delete "$PROJECT_ROOT/assets/" "$app_dst/assets/"
    else
      rm -rf "$app_dst/assets"
      mkdir -p "$app_dst/assets"
      cp -a "$PROJECT_ROOT/assets/." "$app_dst/assets/"
    fi
  fi

  # Never ship registration or local data DB state from the build host.
  rm -f "$app_dst"/*.db "$app_dst"/*.sqlite "$app_dst"/*.sqlite3
  rm -f "$app_dst/$ACTIVE_APP_SETTINGS_FILE"
  rm -f "$app_dst/pa_app_settings.json" "$app_dst/zero_pi_settings.json"
  rm -f "$app_dst/$ACTIVE_OWNER_REG_FILE_PRIMARY" "$app_dst/$ACTIVE_OWNER_REG_FILE_SECONDARY"
  rm -f "$app_dst/pa_owner_registration.json" "$app_dst/zero_owner_registration.json" "$app_dst/owner_registration.json"

  # Write a deterministic per-profile app settings baseline for shipped images.
  cat > "$app_dst/$ACTIVE_APP_SETTINGS_FILE" <<EOF
{
  "auto_open_email_on_login": ${auto_email_on_login},
  "preferred_web_browser": "${browser_pref}"
}
EOF

  mkdir -p "$autostart_dir"
  mkdir -p "$applications_dir"
  mkdir -p "$desktop_dir"
  mkdir -p "$(dirname "$launcher_path")"

  rm -f "$applications_dir/assistant.desktop" "$desktop_dir/Assistant.desktop"

  cat > "$launcher_path" <<EOF
#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:0
export XAUTHORITY=/home/${APP_USER}/.Xauthority
export AISS_DEVICE_PROFILE="__BUILD_PROFILE__"
cd /home/${APP_USER}/${ACTIVE_APP_HOME_REL}

if pgrep -f "${ACTIVE_APP_ENTRY}" >/dev/null 2>&1; then
  exit 0
fi

exec /usr/bin/python3 /home/${APP_USER}/${ACTIVE_APP_HOME_REL}/${ACTIVE_APP_ENTRY}
EOF
  sed -i "s|__BUILD_PROFILE__|$BUILD_PROFILE|g" "$launcher_path"
  chmod +x "$launcher_path"

  cat > "$autostart_dir/${ACTIVE_AUTOSTART_NAME}" <<EOF
[Desktop Entry]
Type=Application
Name=${ACTIVE_APP_DISPLAY_NAME}
Comment=Launch ${ACTIVE_APP_DISPLAY_NAME} at desktop login
Exec=/usr/local/bin/${ACTIVE_LAUNCHER_NAME}
Path=/home/${APP_USER}/${ACTIVE_APP_HOME_REL}
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

  cat > "$applications_dir/pi-assistant.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=PI ASSISTANT
Comment=Start ${ACTIVE_APP_DISPLAY_NAME}
Exec=/usr/local/bin/${ACTIVE_LAUNCHER_NAME}
Path=/home/${APP_USER}/${ACTIVE_APP_HOME_REL}
Terminal=false
Categories=Utility;
StartupNotify=true
EOF

  cp "$applications_dir/pi-assistant.desktop" "$desktop_dir/PI ASSISTANT.desktop"
  chmod +x "$applications_dir/pi-assistant.desktop" "$desktop_dir/PI ASSISTANT.desktop"

  if [[ "$BUILD_PROFILE" == "zero2-minimal-x" ]]; then
    mkdir -p "$root_mount/etc/systemd/system/getty@tty1.service.d"
    cat > "$root_mount/etc/systemd/system/getty@tty1.service.d/autologin.conf" <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin ${APP_USER} --noclear %I \$TERM
EOF

    mkdir -p "$user_home"
    cat > "$user_home/.xinitrc" <<'EOF'
#!/usr/bin/env bash
xset -dpms s off s noblank >/dev/null 2>&1 || true
openbox-session >/tmp/openbox-session.log 2>&1 &
exec /usr/local/bin/__LAUNCHER_NAME__
EOF
  sed -i "s|__LAUNCHER_NAME__|$ACTIVE_LAUNCHER_NAME|g" "$user_home/.xinitrc"
    chmod +x "$user_home/.xinitrc"

    touch "$user_home/.bash_profile"
    if ! grep -q 'PA_MINIMAL_STARTX' "$user_home/.bash_profile" 2>/dev/null; then
      cat >> "$user_home/.bash_profile" <<'EOF'

# PA_MINIMAL_STARTX: auto-start X/PA on tty1 for zero2-minimal-x profile.
if [[ -z "${DISPLAY:-}" ]] && [[ "$(tty)" == "/dev/tty1" ]]; then
  startx >/tmp/startx-pa.log 2>&1
fi
EOF
    fi
  fi

  # Normalize ownership for runtime-writable app/config files.
  # Script runs as root during staging, but the app runs as APP_USER.
  chown -R "${APP_USER}:${APP_USER}" "$app_dst" 2>/dev/null || true
  chown -R "${APP_USER}:${APP_USER}" "$autostart_dir" "$applications_dir" "$desktop_dir" 2>/dev/null || true
}

verify_staged_payload() {
  local root_mount="$1"
  local app_root="${root_mount}/home/${APP_USER}/AISS"
  local app_home="${root_mount}/home/${APP_USER}/${ACTIVE_APP_HOME_REL}"
  local main_py="${app_home}/${ACTIVE_APP_ENTRY}"
  local launcher_path="${root_mount}/usr/local/bin/${ACTIVE_LAUNCHER_NAME}"
  local autostart_path="${root_mount}/home/${APP_USER}/.config/autostart/${ACTIVE_AUTOSTART_NAME}"

  log "Verifying staged payload..."

  if [[ ! -d "$app_root" ]]; then
    error "Payload verification failed: missing app root directory $app_root"
    return 1
  fi

  if [[ ! -d "$app_home" ]]; then
    error "Payload verification failed: missing app directory $app_home"
    return 1
  fi

  if [[ ! -s "$main_py" ]]; then
    error "Payload verification failed: missing or empty main app file $main_py"
    return 1
  fi

  if command -v python3 >/dev/null 2>&1; then
    if ! python3 -m py_compile "$main_py" >/dev/null 2>&1; then
      error "Payload verification failed: python compile check failed for $main_py"
      return 1
    fi
  else
    warn "python3 not available on build host; skipping compile verification for $main_py"
  fi

  if command -v python3 >/dev/null 2>&1; then
    if ! python3 - "$main_py" <<'PY'
import re
import sys

path = sys.argv[1]
with open(path, "r", encoding="utf-8") as f:
    source = f.read()

# Validate callback references like: ("LABEL", self.some_handler, ...)
callback_refs = set(re.findall(r'\(\s*["\"][^"\"]+["\"]\s*,\s*self\.([A-Za-z_][A-Za-z0-9_]*)\s*,', source))
if not callback_refs:
    sys.exit(0)

defined = set(re.findall(r'^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(', source, re.MULTILINE))
missing = sorted(name for name in callback_refs if name not in defined)
if missing:
    sys.stderr.write("Missing callback definition(s): " + ", ".join(missing) + "\n")
    sys.exit(1)
PY
    then
      error "Payload verification failed: one or more referenced UI callback handlers are missing in $main_py"
      return 1
    fi
  else
    warn "python3 not available on build host; skipping callback reference verification for $main_py"
  fi

  if [[ ! -x "$launcher_path" ]]; then
    error "Payload verification failed: missing or non-executable launcher $launcher_path"
    return 1
  fi

  if [[ ! -f "$autostart_path" ]]; then
    error "Payload verification failed: missing autostart file $autostart_path"
    return 1
  fi

  local file_count
  file_count=$(find "$app_home" -type f | wc -l | tr -d ' ')
  if [[ -z "$file_count" || "$file_count" -lt 1 ]]; then
    error "Payload verification failed: staged app directory appears empty: $app_home"
    return 1
  fi

  local expected_manifest=""
  local actual_manifest=""
  local missing_manifest=""
  local unexpected_manifest=""
  expected_manifest="$(mktemp /tmp/pa_expected_manifest_XXXXXX.txt)"
  actual_manifest="$(mktemp /tmp/pa_actual_manifest_XXXXXX.txt)"
  missing_manifest="$(mktemp /tmp/pa_missing_manifest_XXXXXX.txt)"
  unexpected_manifest="$(mktemp /tmp/pa_unexpected_manifest_XXXXXX.txt)"

  # Compare relative file manifests to prove transfer completeness.
  (
    cd "$ACTIVE_APP_SRC_ROOT"
    find . -type f \
      | sed 's#^\./##' \
      | grep -Ev '(^\.git/|(^|/)ship_records/|(^|/)__pycache__/|(^|/)\.venv/|\.pyc$|\.pyo$|\.db$|\.sqlite$|\.sqlite3$|(^|/)pa_app_settings\.json$|(^|/)zero_pi_settings\.json$|(^|/)pa_owner_registration\.json$|(^|/)zero_owner_registration\.json$|(^|/)owner_registration\.json$)' \
      | sort
  ) > "$expected_manifest"

  if [[ -d "$PROJECT_ROOT/assets" ]]; then
    (
      cd "$PROJECT_ROOT"
      find assets -type f \
        | sed 's#^\./##' \
        | sort
    ) >> "$expected_manifest"
    sort -o "$expected_manifest" "$expected_manifest"
  fi

  (
    cd "$app_home"
    find . -type f \
      | sed 's#^\./##' \
      | grep -Ev '(^\.git/|(^|/)ship_records/|(^|/)__pycache__/|(^|/)\.venv/|\.pyc$|\.pyo$|\.db$|\.sqlite$|\.sqlite3$|(^|/)pa_app_settings\.json$|(^|/)zero_pi_settings\.json$|(^|/)pa_owner_registration\.json$|(^|/)zero_owner_registration\.json$|(^|/)owner_registration\.json$)' \
      | sort
  ) > "$actual_manifest"

  comm -23 "$expected_manifest" "$actual_manifest" > "$missing_manifest"
  local missing_count
  missing_count=$(wc -l < "$missing_manifest" | tr -d ' ')

  if [[ "$missing_count" -gt 0 ]]; then
    error "Payload verification failed: $missing_count expected file(s) missing on staged SD card."
    error "Missing examples:"
    sed -n '1,20p' "$missing_manifest" | while IFS= read -r line; do
      error "  - $line"
    done
    rm -f "$expected_manifest" "$actual_manifest" "$missing_manifest" "$unexpected_manifest"
    return 1
  fi

  comm -13 "$expected_manifest" "$actual_manifest" > "$unexpected_manifest"
  local unexpected_count
  unexpected_count=$(wc -l < "$unexpected_manifest" | tr -d ' ')

  if [[ "$unexpected_count" -gt 0 ]]; then
    error "Payload verification failed: $unexpected_count unexpected file(s) were staged on SD card."
    error "Unexpected examples:"
    sed -n '1,20p' "$unexpected_manifest" | while IFS= read -r line; do
      error "  + $line"
    done
    rm -f "$expected_manifest" "$actual_manifest" "$missing_manifest" "$unexpected_manifest"
    return 1
  fi

  if command -v python3 >/dev/null 2>&1; then
    if ! EXPECTED_MANIFEST="$expected_manifest" \
      ACTIVE_APP_SRC_ROOT="$ACTIVE_APP_SRC_ROOT" \
      PROJECT_ROOT="$PROJECT_ROOT" \
      STAGED_APP_HOME="$app_home" \
      python3 - <<'PY'
import hashlib
import os
import sys

manifest = os.environ["EXPECTED_MANIFEST"]
active_root = os.environ["ACTIVE_APP_SRC_ROOT"]
project_root = os.environ["PROJECT_ROOT"]
staged_root = os.environ["STAGED_APP_HOME"]

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

missing = []
mismatch = []

with open(manifest, "r", encoding="utf-8") as f:
    rel_paths = [line.strip() for line in f if line.strip()]

for rel in rel_paths:
    src = os.path.join(active_root, rel)
    if not os.path.exists(src) and rel.startswith("assets/"):
        src = os.path.join(project_root, rel)
    dst = os.path.join(staged_root, rel)

    if not os.path.exists(src):
        missing.append(f"source missing: {rel}")
        continue
    if not os.path.exists(dst):
        missing.append(f"staged missing: {rel}")
        continue

    src_hash = sha256(src)
    dst_hash = sha256(dst)
    if src_hash != dst_hash:
        mismatch.append((rel, src_hash, dst_hash))

if missing or mismatch:
    if missing:
        sys.stderr.write(f"missing files: {len(missing)}\n")
        for line in missing[:20]:
            sys.stderr.write(f"  - {line}\n")
    if mismatch:
        sys.stderr.write(f"hash mismatches: {len(mismatch)}\n")
        for rel, src_hash, dst_hash in mismatch[:20]:
            sys.stderr.write(f"  ! {rel}\n")
            sys.stderr.write(f"    src: {src_hash}\n")
            sys.stderr.write(f"    dst: {dst_hash}\n")
    sys.exit(1)

print(f"hash verified: {len(rel_paths)} file(s)")
PY
    then
      error "Payload verification failed: source and staged file hashes do not match."
      rm -f "$expected_manifest" "$actual_manifest" "$missing_manifest" "$unexpected_manifest"
      return 1
    fi
  else
    warn "python3 not available on build host; skipping hash verification for staged payload"
  fi

  rm -f "$expected_manifest" "$actual_manifest" "$missing_manifest" "$unexpected_manifest"

  log "Payload verification passed: ${file_count} files staged under /home/${APP_USER}/${ACTIVE_APP_HOME_REL}"
  return 0
}

show_staged_directory_structure() {
  local root_mount="$1"
  local app_root="${root_mount}/home/${APP_USER}/AISS"
  local launcher_dir="${root_mount}/usr/local/bin"
  local autostart_dir="${root_mount}/home/${APP_USER}/.config/autostart"

  log "Staged SD directory structure:"
  printf '\n%s\n' "[${app_root}]"
  ls -laR "$app_root"
  printf '\n%s\n' "[${launcher_dir}]"
  ls -la "$launcher_dir"
  printf '\n%s\n' "[${autostart_dir}]"
  ls -la "$autostart_dir"
}

show_removal_instructions() {
  local disk="$1"

  if (( MOUNTED_BY_SCRIPT == 1 )); then
    if [[ -n "$SCRIPT_ROOT_MOUNT" ]] && mountpoint -q "$SCRIPT_ROOT_MOUNT"; then
      umount "$SCRIPT_ROOT_MOUNT" || warn "Could not unmount $SCRIPT_ROOT_MOUNT"
    fi
    if [[ -n "$SCRIPT_BOOT_MOUNT" ]] && mountpoint -q "$SCRIPT_BOOT_MOUNT"; then
      umount "$SCRIPT_BOOT_MOUNT" || warn "Could not unmount $SCRIPT_BOOT_MOUNT"
    fi
  fi

  sync
  log "Dependency staging complete."
  printf "\n"
  printf "Next steps:\n"
  printf "1) Safely unmount/eject the card from this system.\n"
  printf "2) Insert the microSD into the target Raspberry Pi.\n"
  printf "3) Boot and let first-boot setup complete.\n"
  if command -v udisksctl >/dev/null 2>&1; then
    if ! unmount_all_partitions_for_disk "$disk"; then
      warn "One or more partitions are still busy. Close open files and eject manually."
      return 0
    fi
    sync
    if udisksctl power-off -b "$disk"; then
      log "Safe to remove SD card now."
    else
      warn "Could not power off $disk. Eject manually, then remove SD card."
    fi
  else
    if ! unmount_all_partitions_for_disk "$disk"; then
      warn "One or more partitions are still busy. Close open files and eject manually."
      return 0
    fi
    log "Safe to remove SD card now."
  fi
}

show_after_action_report() {
  local disk="$1"
  local boot_mount="$2"
  local root_mount="$3"
  local elapsed_sec="$4"

  local mode_label=""
  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    mode_label="Raw clone (running system source disk -> target SD)"
  elif (( STAGE_ONLY == 1 )); then
    mode_label="Staging-only (pre-imaged bootable SD expected)"
  else
    mode_label="Imaging + staging"
  fi

  local status_file="N/A (clone mode)"
  if (( CLONE_RUNNING_SYSTEM == 0 )); then
    status_file="$boot_mount/$ACTIVE_FIRSTBOOT_STATUS_FILE"
    if [[ -d "$boot_mount/firmware" ]]; then
      status_file="$boot_mount/firmware/$ACTIVE_FIRSTBOOT_STATUS_FILE"
    fi
  fi

  local app_home="${root_mount}/home/${APP_USER}/${ACTIVE_APP_HOME_REL}"
  local launcher_path="${root_mount}/usr/local/bin/${ACTIVE_LAUNCHER_NAME}"
  local firstboot_service="${root_mount}/etc/systemd/system/${ACTIVE_FIRSTBOOT_SERVICE_NAME}"
  local autostart_path="${root_mount}/home/${APP_USER}/.config/autostart/${ACTIVE_AUTOSTART_NAME}"

  local staged_file_count="0"
  if [[ -d "$app_home" ]]; then
    staged_file_count="$(find "$app_home" -type f | wc -l | tr -d ' ')"
  fi

  printf "\n"
  printf "========================================\n"
  printf " AFTER ACTION REPORT\n"
  printf "========================================\n"
  printf "Status: SUCCESS - SD preparation completed.\n"
  printf "Mode: %s\n" "$mode_label"
  printf "Application: %s\n" "$ACTIVE_APP_DISPLAY_NAME"
  printf "Target Disk: %s\n" "$disk"
  printf "Boot Partition: %s\n" "${boot_mount:-N/A (clone mode)}"
  printf "Root Partition: %s\n" "${root_mount:-N/A (clone mode)}"
  printf "Target App User: %s\n" "$APP_USER"
  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    printf "Staged App Path: %s\n" "N/A (clone mode)"
    printf "Staged File Count: %s\n" "N/A (clone mode)"
    printf "Launcher Present: %s\n" "N/A (clone mode)"
    printf "Autostart Entry Present: %s\n" "N/A (clone mode)"
    printf "First-Boot Service Present: %s\n" "N/A (clone mode)"
  else
    printf "Staged App Path: %s\n" "$app_home"
    printf "Staged File Count: %s\n" "$staged_file_count"
    printf "Launcher Present: %s\n" "$([[ -x "$launcher_path" ]] && echo yes || echo no)"
    printf "Autostart Entry Present: %s\n" "$([[ -f "$autostart_path" ]] && echo yes || echo no)"
    printf "First-Boot Service Present: %s\n" "$([[ -f "$firstboot_service" ]] && echo yes || echo no)"
  fi
  printf "First-Boot Status File (target): %s\n" "$status_file"
  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    printf "Registration Flow: Mirrors source system state (direct clone).\n"
  else
    printf "Registration Flow: First app launch opens registration if not yet registered.\n"
  fi
  if [[ "$elapsed_sec" =~ ^[0-9]+$ && "$elapsed_sec" -gt 0 ]]; then
    printf "Elapsed Time: %s seconds\n" "$elapsed_sec"
  fi
  printf "Completed At: %s\n" "$(date '+%Y-%m-%d %H:%M:%S %Z')"
  printf "========================================\n"
}

generate_shipping_record_on_finish() {
  local elapsed_sec="${ELAPSED_SEC:-0}"
  if [[ ! "$elapsed_sec" =~ ^[0-9]+$ ]]; then
    elapsed_sec=0
  fi

  local labor_cost
  labor_cost=$(awk "BEGIN {printf \"%.2f\", (${elapsed_sec}/3600)*${LABOR_RATE_PER_HOUR}}")

  local version_label="${ALAMODE_VERSION:-}"
  if [[ -z "$version_label" ]]; then
    local entry_path="$ACTIVE_APP_SRC_ROOT/$ACTIVE_APP_ENTRY"
    if [[ -f "$entry_path" ]]; then
      version_label="$(grep -m1 -E '^[[:space:]]*SYSTEM_ID[[:space:]]*=' "$entry_path" | sed -E 's/^[^=]*=[[:space:]]*["'"'"']?([^"'"'"']+)["'"'"']?.*$/\1/' || true)"
    fi
  fi
  if [[ -z "$version_label" ]]; then
    if (( STAGE_ONLY == 1 )); then
      version_label="Raspberry Pi OS (pre-imaged)"
    else
      version_label="Raspberry Pi OS"
    fi
  fi

  local image_label="${ALAMODE_IMAGE_PATH:-}"
  if [[ -z "$image_label" ]]; then
    if (( STAGE_ONLY == 1 )); then
      image_label="(pre-imaged card provided)"
    else
      image_label="(selected in Imager GUI)"
    fi
  fi

  local edition_label="${VERTICAL_MARKET_EDITION:-}"
  if [[ -z "$edition_label" ]]; then
    edition_label="$ACTIVE_APP_DISPLAY_NAME"
  fi

  echo "---" >> create_shippable_pa_sd.log
  echo "$(date): Edition: $edition_label, Version: $version_label, Image: $image_label, Time: $elapsed_sec sec, Cost: $labor_cost USD" >> create_shippable_pa_sd.log
  apply_output_ownership "create_shippable_pa_sd.log"

  local serial_num
  serial_num=$(get_next_serial)
  local user
  user=$(logname 2>/dev/null || echo "$USER")
  local timestamp
  timestamp=$(date)
  local app_title="${ACTIVE_APP_DISPLAY_NAME:-AISS Assistant}"
  local build_profile_label="${BUILD_PROFILE:-standard}"
  generate_pdf_record "$serial_num" "$user" "$timestamp" "$version_label" "$image_label" "$elapsed_sec" "$labor_cost" "$app_title" "$build_profile_label" "$edition_label"
}

prompt_post_build_action() {
  local mode_label=""
  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    mode_label="SD cloned from running system"
  elif (( STAGE_ONLY == 1 )); then
    mode_label="AI app staged to SD storage device"
  else
    mode_label="AI app imaged to SD storage device"
  fi

  printf "\n"
  printf "========================================\n"
  printf " %s\n" "$mode_label"
  printf "========================================\n"

  while true; do
    read -r -p "Done? [y/n]: " action
    case "${action,,}" in
      y|yes)
        log "Operator selected: Done"
        generate_shipping_record_on_finish
        return 0
        ;;
      n|no|create\ another|create|another|c)
        log "Operator selected: Create another"
        exec "$0" "${ORIGINAL_ARGS[@]}"
        ;;
      *)
        warn "Invalid input. Type y for Done or n to create another."
        ;;
    esac
  done
}

get_next_serial() {
  # Honour a pre-generated serial from the shipping station so both
  # the DB record and the PDF carry the same number.
  if [[ -n "${AISS_SERIAL_NUMBER:-}" ]]; then
    echo "$AISS_SERIAL_NUMBER"
    return
  fi
  local logfile="create_shippable_pa_sd.log"
  if [[ ! -f "$logfile" ]]; then
    echo 1
    return
  fi
  local count
  count=$(grep -c '^---$' "$logfile" 2>/dev/null || echo 0)
  echo $((count + 1))
}

main() {
  if (( LOG_TIMING == 1 )); then
    START_TIME=$(get_epoch_ms)
  fi
  parse_args "$@"
  configure_active_app_profile
  # Shipping station overrides — allow explicit variant selection without
  # modifying this script. Set via env vars on the sudo command line.
  if [[ -n "${ZERO_APP_ENTRY:-}" ]]; then
    ACTIVE_APP_ENTRY="$ZERO_APP_ENTRY"
  fi
  if [[ -n "${ZERO_APP_DB_NAME:-}" ]]; then
    ACTIVE_APP_DB_NAME="$ZERO_APP_DB_NAME"
  fi
  if [[ -n "${ZERO_APP_DISPLAY_NAME:-}" ]]; then
    ACTIVE_APP_DISPLAY_NAME="$ZERO_APP_DISPLAY_NAME"
  fi
  validate_migration_configuration
  announce_install_mode

  require_cmd lsblk
  require_cmd awk
  require_cmd numfmt
  require_cmd mountpoint
  require_cmd mount
  require_cmd umount
  require_cmd findmnt

  if (( CLONE_RUNNING_SYSTEM == 0 && STAGE_ONLY == 0 )); then
    require_cmd "$IMAGER_BIN"
    log "Imaging mode enabled: elapsed time includes Imager write/verify duration."
  elif (( CLONE_RUNNING_SYSTEM == 1 )); then
    log "Clone mode enabled: target SD will be a raw disk clone of this running system source disk."
  else
    log "Stage-only mode enabled: expecting an already-imaged bootable SD card."
  fi

  local disk
  if [[ -n "$TARGET_DISK" ]]; then
    disk="$TARGET_DISK"
    log "Using provided disk: $disk"
  else
    log "No --disk provided. Waiting for mounted SD card..."
    disk="$(wait_for_mounted_sd_card)"
    log "Detected SD card: $disk"
  fi

  verify_expected_card_size "$disk"

  if (( DRY_RUN == 1 )); then
    log "Dry-run complete: SD card detection and size validation passed."
    exit 0
  fi

  if (( CLONE_RUNNING_SYSTEM == 0 && STAGE_ONLY == 0 )); then
    launch_imager_and_wait "$disk"
  fi

  if (( CLONE_RUNNING_SYSTEM == 1 )); then
    local source_disk=""
    if ! source_disk="$(detect_clone_source_disk)"; then
      error "Could not auto-detect running system source disk for clone mode."
      error "Retry with --source-disk <device>, for example: --source-disk /dev/mmcblk0"
      exit 1
    fi

    log "Using clone source disk: $source_disk"
    clone_disk_raw "$source_disk" "$disk"

    if (( LOG_TIMING == 1 )); then
      END_TIME=$(get_epoch_ms)
      ELAPSED_MS=$((END_TIME - START_TIME))
      if (( ELAPSED_MS < 0 )); then
        ELAPSED_MS=0
      fi
      ELAPSED_SEC=$((ELAPSED_MS / 1000))
      if (( ELAPSED_SEC == 0 && ELAPSED_MS > 0 )); then
        ELAPSED_SEC=1
      fi
      local elapsed_min_clone=$(awk "BEGIN {print $ELAPSED_SEC/60}")
      local labor_cost_clone
      labor_cost_clone=$(awk "BEGIN {printf \"%.2f\", ($ELAPSED_SEC/3600)*$LABOR_RATE_PER_HOUR}")
      log "Total elapsed time: $ELAPSED_SEC seconds ($elapsed_min_clone min)"
      log "Labor cost (@\$${LABOR_RATE_PER_HOUR}/hr): $labor_cost_clone USD"
    fi

    show_after_action_report "$disk" "" "" "$ELAPSED_SEC"
    show_removal_instructions "$disk"
    prompt_post_build_action
    return 0
  fi

  local boot_mount=""
  local root_mount=""
  local mount_pair=""
  if mount_pair="$(detect_or_mount_partitions "$disk")"; then
    boot_mount="${mount_pair%%|*}"
    root_mount="${mount_pair#*|}"
  fi

  if [[ -z "$boot_mount" || -z "$root_mount" ]]; then
    error "Could not detect mounted boot/root partitions on $disk."
    error "Mount the partitions, then re-run this script."
    exit 1
  fi

  log "Detected boot partition: $boot_mount"
  log "Detected root partition: $root_mount"

  if ! APP_USER="$(detect_target_app_user "$root_mount" "$boot_mount")"; then
    error "Could not determine target app user from imaged SD card."
    error "Set APP_USER explicitly and retry, e.g.: sudo APP_USER=user ./create_shippable_pa_sd.sh"
    exit 1
  fi
  log "Using target app user: $APP_USER"
  log "Using build profile: $BUILD_PROFILE"
  log "Using app source root: $ACTIVE_APP_SRC_ROOT"
  log "Using app entrypoint: $ACTIVE_APP_ENTRY"

  write_firstboot_payload "$boot_mount" "$root_mount"
  stage_app_payload "$root_mount"
  migrate_source_data_into_staged_db "$root_mount"
  if ! verify_staged_payload "$root_mount"; then
    error "Staging aborted: required app payload was not written to SD card correctly."
    exit 1
  fi
  show_staged_directory_structure "$root_mount"

  if (( LOG_TIMING == 1 )); then
    END_TIME=$(get_epoch_ms)
    ELAPSED_MS=$((END_TIME - START_TIME))
    if (( ELAPSED_MS < 0 )); then
      ELAPSED_MS=0
    fi
    ELAPSED_SEC=$((ELAPSED_MS / 1000))
    if (( ELAPSED_SEC == 0 && ELAPSED_MS > 0 )); then
      ELAPSED_SEC=1
    fi
    local elapsed_min=$(awk "BEGIN {print $ELAPSED_SEC/60}")
    if (( STAGE_ONLY == 1 )); then
      log "Stage-only elapsed time: $ELAPSED_SEC seconds ($elapsed_min min)"
      log "Stage-only mode excludes Raspberry Pi Imager write/verify time."
    else
      local labor_cost
      labor_cost=$(awk "BEGIN {printf \"%.2f\", ($ELAPSED_SEC/3600)*$LABOR_RATE_PER_HOUR}")
      log "Total elapsed time: $ELAPSED_SEC seconds ($elapsed_min min)"
      log "Labor cost (@\$${LABOR_RATE_PER_HOUR}/hr): $labor_cost USD"
    fi
  fi

  show_after_action_report "$disk" "$boot_mount" "$root_mount" "$ELAPSED_SEC"
  show_removal_instructions "$disk"

  prompt_post_build_action
}

main "$@"

#!/usr/bin/env bash
set -Eeuo pipefail

log() {
  printf "[INFO] %s\n" "$*"
}

warn() {
  printf "[WARN] %s\n" "$*"
}

error() {
  printf "[ERROR] %s\n" "$*" >&2
}

if ! command -v apt-get >/dev/null 2>&1; then
  error "apt-get is required on this system."
  exit 1
fi

log "Optional installer started."
log "This script is intended for post-boot, on-demand use from PI Assistant Tasks."

SELECTED_BROWSER=""
EMAIL_ONLY="0"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --browser)
      SELECTED_BROWSER="${2:-}"
      shift 2
      ;;
    --browser=*)
      SELECTED_BROWSER="${1#*=}"
      shift
      ;;
    --email-only)
      EMAIL_ONLY="1"
      shift
      ;;
    *)
      warn "Ignoring unknown argument: $1"
      shift
      ;;
  esac
done

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  log "Requesting sudo privileges..."
  sudo -v
fi

run_as_root() {
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

run_as_user() {
  local target_user="$1"
  shift

  if [[ -z "$target_user" ]]; then
    "$@"
    return
  fi

  if [[ "$(id -un)" == "$target_user" ]]; then
    "$@"
  elif [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    sudo -u "$target_user" "$@"
  else
    sudo -u "$target_user" "$@"
  fi
}

detect_owner_user() {
  if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
    printf "%s\n" "$SUDO_USER"
    return
  fi

  local ln_user=""
  ln_user="$(logname 2>/dev/null || true)"
  if [[ -n "$ln_user" && "$ln_user" != "root" ]]; then
    printf "%s\n" "$ln_user"
    return
  fi

  id -un
}

detect_model_string() {
  if [[ -r /proc/device-tree/model ]]; then
    tr -d '\0' < /proc/device-tree/model 2>/dev/null || true
  else
    uname -m
  fi
}

detect_build_profile() {
  local model
  model="$(detect_model_string | tr '[:upper:]' '[:lower:]')"
  if [[ "$model" == *"zero"* ]]; then
    printf "%s\n" "zero2"
    return
  fi

  local profile="${AISS_DEVICE_PROFILE:-}"
  if [[ -n "$profile" ]]; then
    printf "%s\n" "${profile,,}"
  else
    printf "%s\n" "standard"
  fi
}

normalize_browser_choice() {
  local raw="${1:-}"
  raw="${raw,,}"
  case "$raw" in
    1|epiphany|epiphany-browser)
      printf "%s\n" "epiphany"
      ;;
    2|chrome|chromium|chromium-browser|google-chrome|google-chrome-stable)
      printf "%s\n" "chrome"
      ;;
    3|firefox|firefox-esr)
      printf "%s\n" "firefox"
      ;;
    *)
      printf "%s\n" ""
      ;;
  esac
}

pick_browser_choice() {
  local is_zero_profile="$1"

  if [[ "$is_zero_profile" == "1" ]]; then
    warn "Pi Zero detected: Chromium/Firefox may be slow or unstable on heavy websites."
    warn "Choose intentionally: only one browser will be installed by this task."
  fi

  while true; do
    printf "\n"
    printf "Choose default browser for this device:\n"
    printf "  1) Epiphany\n"
    printf "  2) Chromium\n"
    printf "  3) Firefox\n"
    read -r -p "Selection [1-3, default 1]: " choice
    local normalized
    normalized="$(normalize_browser_choice "${choice:-1}")"
    if [[ -n "$normalized" ]]; then
      printf "%s\n" "$normalized"
      return 0
    fi
    warn "Please enter 1, 2, or 3."
  done
}

find_app_root() {
  local owner_user="$1"
  local script_dir=""
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

  local owner_home=""
  owner_home="$(getent passwd "$owner_user" | awk -F: '{print $6}' 2>/dev/null || true)"

  local candidates=()
  if [[ -n "$owner_home" ]]; then
    candidates+=("$owner_home/AISS/Alamode")
  fi
  candidates+=("$script_dir")

  local c
  for c in "${candidates[@]}"; do
    if [[ -d "$c" && ( -f "$c/pi_zero_assistant.py" || -f "$c/alamode_personal_assistant.py" ) ]]; then
      printf "%s\n" "$c"
      return 0
    fi
  done

  return 1
}

resolve_settings_file() {
  local app_root="$1"
  local profile="$2"

  if [[ -f "$app_root/zero_pi_settings.json" ]]; then
    printf "%s\n" "$app_root/zero_pi_settings.json"
    return 0
  fi
  if [[ -f "$app_root/pa_app_settings.json" ]]; then
    printf "%s\n" "$app_root/pa_app_settings.json"
    return 0
  fi

  if [[ "$profile" == zero2* ]]; then
    printf "%s\n" "$app_root/zero_pi_settings.json"
  else
    printf "%s\n" "$app_root/pa_app_settings.json"
  fi
}

persist_browser_preference() {
  local settings_file="$1"
  local browser_pref="$2"

  python3 - "$settings_file" "$browser_pref" <<'PY'
import json
import os
import sys

path = sys.argv[1]
browser = sys.argv[2]

payload = {}
if os.path.exists(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            payload.update(data)
    except Exception:
        pass

payload["preferred_web_browser"] = browser

with open(path, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
PY
}

set_xdg_default_browser() {
  local owner_user="$1"
  local browser_pref="$2"

  local desktop_id=""
  case "$browser_pref" in
    firefox)
      if [[ -f /usr/share/applications/firefox-esr.desktop ]]; then
        desktop_id="firefox-esr.desktop"
      elif [[ -f /usr/share/applications/firefox.desktop ]]; then
        desktop_id="firefox.desktop"
      fi
      ;;
    chrome)
      if [[ -f /usr/share/applications/chromium-browser.desktop ]]; then
        desktop_id="chromium-browser.desktop"
      elif [[ -f /usr/share/applications/chromium.desktop ]]; then
        desktop_id="chromium.desktop"
      elif [[ -f /usr/share/applications/google-chrome.desktop ]]; then
        desktop_id="google-chrome.desktop"
      fi
      ;;
    epiphany)
      if [[ -f /usr/share/applications/org.gnome.Epiphany.desktop ]]; then
        desktop_id="org.gnome.Epiphany.desktop"
      elif [[ -f /usr/share/applications/epiphany.desktop ]]; then
        desktop_id="epiphany.desktop"
      fi
      ;;
  esac

  if [[ -z "$desktop_id" ]]; then
    warn "No desktop entry found to set XDG default browser for '$browser_pref'."
    return 0
  fi

  if ! command -v xdg-settings >/dev/null 2>&1; then
    warn "xdg-settings not found; skipping desktop default browser registration."
    return 0
  fi

  if run_as_user "$owner_user" xdg-settings set default-web-browser "$desktop_id"; then
    log "Default desktop browser set to $desktop_id for $owner_user"
  else
    warn "Unable to set default desktop browser for $owner_user"
  fi
}

apt_package_has_candidate() {
  local pkg="$1"
  local candidate=""

  if ! command -v apt-cache >/dev/null 2>&1; then
    return 1
  fi

  candidate="$(apt-cache policy "$pkg" 2>/dev/null | awk '/Candidate:/ {print $2; exit}')"
  [[ -n "$candidate" && "$candidate" != "(none)" ]]
}

install_requested_browser() {
  local browser_pref="$1"
  case "$browser_pref" in
    epiphany)
      log "Installing Epiphany (required on Zero profile)..."
      if run_as_root apt-get install -y epiphany-browser; then
        log "Epiphany installed."
      else
        warn "Epiphany install failed."
      fi
      ;;
    firefox)
      log "Installing Firefox..."
      if run_as_root apt-get install -y firefox-esr; then
        log "Firefox installed."
      else
        warn "Firefox install failed."
      fi
      ;;
    chrome)
      log "Installing Chrome option (Chromium)..."
      local installed=0

      if apt_package_has_candidate chromium; then
        if run_as_root apt-get install -y chromium; then
          log "Chromium installed (chromium package)."
          installed=1
        else
          warn "Chromium install attempt failed for package 'chromium'."
        fi
      fi

      if [[ $installed -eq 0 ]] && apt_package_has_candidate chromium-browser; then
        if run_as_root apt-get install -y chromium-browser; then
          log "Chromium installed (chromium-browser package)."
          installed=1
        else
          warn "Chromium install attempt failed for package 'chromium-browser'."
        fi
      fi

      if [[ $installed -eq 0 ]]; then
        warn "Chromium install failed: no installable apt package candidate found (tried: chromium, chromium-browser)."
      fi
      ;;
  esac
}

purge_browser_packages() {
  local label="$1"
  shift
  local packages=("$@")
  local to_remove=()
  local pkg
  for pkg in "${packages[@]}"; do
    if dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q "install ok installed"; then
      to_remove+=("$pkg")
    fi
  done

  if [[ ${#to_remove[@]} -eq 0 ]]; then
    return 0
  fi

  warn "Removing non-selected browser family: ${label} (${to_remove[*]})"
  if run_as_root apt-get purge -y "${to_remove[@]}"; then
    log "Removed ${label} browser packages."
  else
    warn "Unable to fully remove ${label} browser packages."
  fi
}

remove_unselected_browsers() {
  local selected="$1"
  case "$selected" in
    epiphany)
      purge_browser_packages "firefox" firefox-esr firefox
      purge_browser_packages "chromium" chromium-browser chromium
      ;;
    firefox)
      purge_browser_packages "epiphany" epiphany-browser
      purge_browser_packages "chromium" chromium-browser chromium
      ;;
    chrome)
      purge_browser_packages "epiphany" epiphany-browser
      purge_browser_packages "firefox" firefox-esr firefox
      ;;
  esac

  # Clean residual dependencies left by purge operations.
  run_as_root apt-get autoremove -y || true
}

verify_browser_binary() {
  local browser_pref="$1"
  case "$browser_pref" in
    epiphany)
      if command -v epiphany-browser >/dev/null 2>&1 || command -v epiphany >/dev/null 2>&1; then
        log "VERIFY epiphany: OK"
      else
        warn "VERIFY epiphany: missing"
      fi
      ;;
    firefox)
      if command -v firefox-esr >/dev/null 2>&1 || command -v firefox >/dev/null 2>&1; then
        log "VERIFY firefox: OK"
      else
        warn "VERIFY firefox: missing"
      fi
      ;;
    chrome)
      if command -v chromium-browser >/dev/null 2>&1 || command -v chromium >/dev/null 2>&1 || command -v google-chrome >/dev/null 2>&1 || command -v google-chrome-stable >/dev/null 2>&1; then
        log "VERIFY chrome/chromium: OK"
      else
        warn "VERIFY chrome/chromium: missing"
      fi
      ;;
  esac
}

report_installed_browsers() {
  local checks=(
    "epiphany|epiphany-browser|epiphany"
    "firefox|firefox-esr|firefox"
    "chrome/chromium|chromium-browser|chromium google-chrome google-chrome-stable"
  )

  log "Browser inventory on this device:"
  local entry label primary candidates found cmd_path
  for entry in "${checks[@]}"; do
    label="${entry%%|*}"
    primary="${entry#*|}"
    primary="${primary%%|*}"
    candidates="${entry##*|}"
    found=""
    for candidate in $candidates; do
      cmd_path="$(command -v "$candidate" 2>/dev/null || true)"
      if [[ -n "$cmd_path" ]]; then
        found="$cmd_path"
        break
      fi
    done
    if [[ -n "$found" ]]; then
      log "  - ${label}: INSTALLED (${found})"
    else
      log "  - ${label}: not installed"
    fi
  done
}

install_email_client_packages() {
  log "Installing email launcher dependencies (xdg-utils)..."
  if run_as_root apt-get install -y xdg-utils; then
    log "xdg-utils installed."
  else
    warn "xdg-utils install failed."
  fi

  if command -v claws-mail >/dev/null 2>&1; then
    log "Email client already present: claws-mail"
    return 0
  fi

  log "Installing email client: claws-mail"
  if run_as_root apt-get install -y claws-mail; then
    log "claws-mail installed."
    return 0
  fi

  warn "claws-mail install failed; trying thunderbird fallback."
  if run_as_root apt-get install -y thunderbird; then
    log "thunderbird installed."
    return 0
  fi

  warn "No desktop email client installed (claws-mail/thunderbird both failed)."
  return 1
}

verify_email_client() {
  if command -v claws-mail >/dev/null 2>&1; then
    log "VERIFY email client: claws-mail (OK)"
    return 0
  fi
  if command -v thunderbird >/dev/null 2>&1; then
    log "VERIFY email client: thunderbird (OK)"
    return 0
  fi
  warn "VERIFY email client: missing"
  return 1
}

OWNER_USER="$(detect_owner_user)"
BUILD_PROFILE="$(detect_build_profile)"
MODEL_STRING="$(detect_model_string)"

log "Detected model: ${MODEL_STRING}"
log "Detected profile: ${BUILD_PROFILE}"
log "Detected owner user: ${OWNER_USER}"

log "Refreshing apt package metadata..."
run_as_root apt-get -o Acquire::Retries=3 update

if [[ "$EMAIL_ONLY" == "1" ]]; then
  log "Mode: email client only (skip FeatherPad/browser policy)."
  install_email_client_packages || true
  verify_email_client || true
  log "Email-only installer complete."
  exit 0
fi

log "Installing FeatherPad..."
if run_as_root apt-get install -y featherpad; then
  log "FeatherPad installed."
else
  warn "FeatherPad install failed."
fi

if [[ -n "$SELECTED_BROWSER" ]]; then
  SELECTED_BROWSER="$(normalize_browser_choice "$SELECTED_BROWSER")"
  if [[ -n "$SELECTED_BROWSER" ]]; then
    log "Browser selected from PA: ${SELECTED_BROWSER}"
  else
    warn "Unsupported browser choice passed from PA; prompting interactively instead."
  fi
fi

if [[ -z "$SELECTED_BROWSER" ]]; then
  if [[ "$BUILD_PROFILE" == zero2* ]]; then
    SELECTED_BROWSER="$(pick_browser_choice "1")"
  else
    SELECTED_BROWSER="$(pick_browser_choice "0")"
  fi
  log "Selected browser: ${SELECTED_BROWSER}"
else
  :
fi

log "Installing only selected browser: ${SELECTED_BROWSER}"
install_requested_browser "$SELECTED_BROWSER"
log "Enforcing single-browser policy (removing non-selected browser families)."
remove_unselected_browsers "$SELECTED_BROWSER"

if command -v featherpad >/dev/null 2>&1; then
  log "VERIFY featherpad: OK"
else
  warn "VERIFY featherpad: missing"
fi

verify_browser_binary "$SELECTED_BROWSER"

APP_ROOT=""
if APP_ROOT="$(find_app_root "$OWNER_USER")"; then
  SETTINGS_FILE="$(resolve_settings_file "$APP_ROOT" "$BUILD_PROFILE")"
  log "Updating browser preference in: $SETTINGS_FILE"
  if [[ -f "$SETTINGS_FILE" && ! -w "$SETTINGS_FILE" ]]; then
    warn "Settings file is not writable by current user; applying update with elevated privileges."
    run_as_root python3 - "$SETTINGS_FILE" "$SELECTED_BROWSER" <<'PY'
import json
import os
import sys

path = sys.argv[1]
browser = sys.argv[2]

payload = {}
if os.path.exists(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            payload.update(data)
    except Exception:
        pass

payload["preferred_web_browser"] = browser

with open(path, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
PY
  else
    persist_browser_preference "$SETTINGS_FILE" "$SELECTED_BROWSER"
  fi
  run_as_root chown "$OWNER_USER:$OWNER_USER" "$SETTINGS_FILE" 2>/dev/null || true
else
  warn "Could not locate app root to persist browser preference."
fi

set_xdg_default_browser "$OWNER_USER" "$SELECTED_BROWSER"

report_installed_browsers

log "Single-browser policy target: ${SELECTED_BROWSER}"

log "Optional installer complete. Selected browser: ${SELECTED_BROWSER}."

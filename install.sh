#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Othor AI · install in one command (docs/self-host.md)
#
#   curl -fsSL https://othor.ai/install.sh | sh                      # asks: this computer or a server
#   curl -fsSL https://othor.ai/install.sh | sh -s -- --local         # try it on this computer
#   curl -fsSL https://othor.ai/install.sh | sh -s -- --domain othor.example.com --smtp smtp://user:pass@mail.example.com:587
#   curl -fsSL https://othor.ai/install.sh | sh -s -- --sample        # the Indigo Thread sample company, from source
#
# What it does: checks Docker, downloads this release's compose and Caddy files into ./othor,
# writes .env with fresh secrets (kept private, chmod 600), starts Othor AI and waits until it
# answers, then prints the address to open. Run it again in the same folder to start an install
# that already exists; your .env is never overwritten.
set -eu

# Everything is inside main, called on the last line: a download cut short runs nothing, and a
# command that reads stdin can't eat the rest of the script when it comes through `curl | sh`
main() {

REPO="othorai/othor-ai"
RAW="${OTHOR_RAW:-https://raw.githubusercontent.com/$REPO}"
DIR="${OTHOR_DIR:-othor}"
MODE=""
DOMAIN=""
SMTP=""
VERSION="${OTHOR_VERSION:-}"
EDITION_IMAGE="${OTHOR_IMAGE:-ghcr.io/othorai/othor}"

say() { printf '%s\n' "$*"; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }
fail() { printf '\nOthor AI install stopped: %s\n' "$*" >&2; exit 1; }

usage() {
	cat <<'EOF'
Othor AI installer

  --local            try it on this computer (https://othor.localhost, mail shown at http://localhost:8025)
  --domain NAME      a server people reach at NAME (its DNS points here; ports 80 and 443 open)
  --smtp URL         your mail server for a --domain install: smtp://, smtps:// or smtp+starttls://
  --internal         with --domain: a name only your network reaches (Caddy's own certificate)
  --sample           the Indigo Thread sample company with a ready brief (from source; needs git, make, uv)
  --version X.Y.Z    a release other than the latest
  --dir PATH         where to install (default ./othor)
EOF
}

while [ $# -gt 0 ]; do
	case "$1" in
		--local) MODE=local ;;
		--sample) MODE=sample ;;
		--domain) [ $# -ge 2 ] || fail "--domain needs a name"; DOMAIN="$2"; MODE="${MODE:-server}"; shift ;;
		--smtp) [ $# -ge 2 ] || fail "--smtp needs a URL"; SMTP="$2"; shift ;;
		--internal) INTERNAL=1 ;;
		--version) [ $# -ge 2 ] || fail "--version needs a number"; VERSION="$2"; shift ;;
		--dir) [ $# -ge 2 ] || fail "--dir needs a path"; DIR="$2"; shift ;;
		-h|--help) usage; exit 0 ;;
		*) usage; fail "unknown option $1" ;;
	esac
	shift
done

# Questions read from the terminal, also when the script itself comes through a pipe
ask() {
	# /dev/tty can exist but have no terminal behind it (CI, a container without a tty): then
	# the question is skipped and the caller's default applies.
	if [ -r /dev/tty ] && printf '%s' "$1" > /dev/tty 2>/dev/null; then
		IFS= read -r REPLY < /dev/tty || REPLY=""
	else
		REPLY=""
	fi
}

# The same for a password: what is typed isn't shown on the screen
ask_secret() {
	stty -echo < /dev/tty 2>/dev/null || true
	ask "$1"
	stty echo < /dev/tty 2>/dev/null || true
	say ""
}

need() { command -v "$1" >/dev/null 2>&1; }

# This install's Compose project (#239): the folder's name and a checksum of its full path, so a
# second install on the same machine gets another name and never shares the first one's volumes
# (where a new POSTGRES_PASSWORD wouldn't match the old database). Stable for a folder.
project_name() {
	here=$(pwd -P)
	base=$(basename "$here" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-' | cut -c1-32)
	sum=$(printf '%s' "$here" | cksum | cut -d' ' -f1)
	printf 'othor_%s_%s\n' "${base:-install}" "$sum"
}

step "1/5 Checking this computer"
need docker || fail "Docker is not installed. Install Docker (https://docs.docker.com/get-docker/), start it, and run this again."
docker info >/dev/null 2>&1 || fail "Docker is installed but not running (or this user can't use it). Start Docker, or add yourself to the docker group, and run this again."
docker compose version >/dev/null 2>&1 || fail "Docker Compose v2 is missing. Install the Compose plugin (https://docs.docker.com/compose/install/)."
cv=$(docker compose version --short 2>/dev/null | sed 's/^v//')
cmaj=$(printf '%s' "$cv" | cut -d. -f1); cmin=$(printf '%s' "$cv" | cut -d. -f2)
if [ "${cmaj:-0}" -lt 2 ] || { [ "${cmaj:-0}" -eq 2 ] && [ "${cmin:-0}" -lt 24 ]; }; then
	fail "Docker Compose $cv is too old; 2.24 or newer is needed."
fi
need curl || fail "curl is missing."
say "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo '?') · Compose $cv"

if [ -z "$MODE" ]; then
	say ""
	say "Where will Othor AI run?"
	say "  1) On this computer, to try it with your own data (https://othor.localhost)"
	say "  2) On a server people reach at a domain name (othor.yourcompany.com)"
	say "  3) On this computer, with the Indigo Thread sample company and a ready brief"
	ask "Choose 1, 2 or 3 [1]: "
	case "$REPLY" in
		2) MODE=server ;;
		3) MODE=sample ;;
		*) MODE=local ;;
	esac
fi

# The sample company is built from the source tree (its generator isn't in the image)
if [ "$MODE" = sample ]; then
	step "2/5 The sample company, from source"
	need git || fail "git is missing (needed for --sample)."
	need make || fail "make is missing (needed for --sample)."
	need uv || fail "uv is missing (needed for --sample): https://docs.astral.sh/uv/getting-started/installation/"
	if [ -d "$DIR/.git" ]; then
		say "Using the copy in $DIR"
	else
		git clone --depth 1 "https://github.com/$REPO.git" "$DIR"
	fi
	cd "$DIR"
	make doctor
	step "3/5 Building and starting (the first time takes a few minutes)"
	make demo
	exit 0
fi

if [ "$MODE" = server ]; then
	if [ -z "$DOMAIN" ]; then ask "The address people will open (e.g. othor.yourcompany.com): "; DOMAIN="$REPLY"; fi
	[ -n "$DOMAIN" ] || fail "a server install needs --domain"
	if [ -z "$SMTP" ]; then ask "Your mail server for the Morning Brief (smtp://user:password@host:587): "; SMTP="$REPLY"; fi
	[ -n "$SMTP" ] || fail "a server install needs --smtp: the Morning Brief and sign-in codes go by email"
	case "$SMTP" in smtp://*|smtps://*|smtp+starttls://*) ;; *) fail "--smtp starts with smtp://, smtps:// or smtp+starttls://" ;; esac
fi

# Try the normal network route once, then prefer IPv4 after a timeout.
download() {
	if curl -fsSL --connect-timeout 5 "$@" </dev/null; then
		return 0
	else
		rc=$?
	fi
	if [ "$rc" -eq 28 ]; then
		printf '  Download timed out; retrying with IPv4.\n' >&2
		curl -4 -fsSL --retry 3 --connect-timeout 5 "$@" </dev/null
	else
		curl -fsSL --retry 3 --connect-timeout 5 "$@" </dev/null
	fi
}

step "2/5 Getting the release"
say "Downloading Othor AI (5 files)..."
if [ -z "$VERSION" ]; then
	say "  Checking the latest release"
	VERSION=$(download --max-time 30 "$RAW/main/.env.selfhost.example" | sed -n 's/^OTHOR_VERSION=//p' | head -1)
	[ -n "$VERSION" ] || fail "couldn't read the latest release from GitHub. Pass --version X.Y.Z."
fi
case "$VERSION" in *[!0-9.]*|"") fail "the version is X.Y.Z, not '$VERSION'" ;; esac
say "Othor AI $VERSION into $DIR"
mkdir -p "$DIR/deploy/selfhost" "$DIR/scripts/selfhost" "$DIR/certs"
cd "$DIR"
FILES="compose.selfhost.yml deploy/selfhost/Caddyfile deploy/selfhost/Caddyfile.internal scripts/selfhost/backup.sh .env.selfhost.example"
# One archive of the release (one request, ~9 MB) rather than five files: a cold file on GitHub's
# raw host took over a minute each on 9 Dec 2026. Falls back to the files one by one.
TARBALL="${OTHOR_TARBALL:-https://codeload.github.com/$REPO/tar.gz/refs/tags/v$VERSION}"
TMPD=$(mktemp -d)
say "  the v$VERSION archive"
if download --max-time 600 "$TARBALL" -o "$TMPD/release.tgz" </dev/null \
	&& TOP=$(tar -tzf "$TMPD/release.tgz" | head -1 | cut -d/ -f1) && [ -n "$TOP" ] \
	&& (cd "$TMPD" && tar -xzf release.tgz $(for f in $FILES; do printf '%s/%s ' "$TOP" "$f"; done)); then
	for f in $FILES; do
		say "  Extracting $f"
		cp "$TMPD/$TOP/$f" "$f"
	done
else
	say "  the archive didn't come through; getting the files one by one"
	for f in $FILES; do
		say "  Downloading $f"
		download --max-time 300 "$RAW/v$VERSION/$f" -o "$f.part" </dev/null || fail "couldn't download $f for v$VERSION"
		mv "$f.part" "$f"
	done
fi
rm -rf "$TMPD"
chmod +x scripts/selfhost/backup.sh

step "3/5 Settings"
secret() {
	if need openssl; then openssl rand -hex 32; else od -An -N32 -tx1 /dev/urandom | tr -d ' \n'; fi
}
# KEY=value in .env, replacing the line if it's there (no sed -i: it differs between Linux and macOS)
setenv() {
	tmp=$(mktemp)
	awk -v k="$1" -v v="$2" 'BEGIN{d=0} index($0, k "=")==1 {print k "=" v; d=1; next} {print} END{if(!d) print k "=" v}' .env > "$tmp"
	cat "$tmp" > .env
	rm -f "$tmp"
}
if [ -f .env ]; then
	say "Keeping your .env (it's never overwritten); the release is set to $VERSION"
	setenv OTHOR_VERSION "$VERSION"
else
	PROJECT=$(project_name)
	OLD_PASSWORD=""
	# A database from another install (or an earlier one whose .env is gone) on this machine.
	if docker volume inspect othor_db-data >/dev/null 2>&1; then
		say ""
		say "There is already an Othor AI database on this machine (Docker volume othor_db-data)."
		say "A second install can't share it: its new password wouldn't match the old database."
		ask "Reuse that database (1) or start this install fresh (2)? [2] "
		case "$REPLY" in
			1) PROJECT=othor
				ask_secret "The existing install's POSTGRES_PASSWORD (from its .env): "
				OLD_PASSWORD="$REPLY"
				[ -n "$OLD_PASSWORD" ] || fail "reusing the database needs its POSTGRES_PASSWORD; otherwise run this again and choose 2 (fresh)."
				say "Reusing it: stop the other install first (docker compose -f compose.selfhost.yml down in its folder)." ;;
			*) say "Starting fresh: this install gets its own Docker volumes ($PROJECT)." ;;
		esac
	elif docker volume inspect "${PROJECT}_db-data" >/dev/null 2>&1; then
		fail "this folder's Docker project ($PROJECT) already has a database but there is no .env to go with it. Restore the .env (or a backup), or remove its volumes to start fresh: docker volume rm ${PROJECT}_db-data ${PROJECT}_othor-data"
	fi
	umask 077
	cp .env.selfhost.example .env
	chmod 600 .env
	setenv OTHOR_VERSION "$VERSION"
	setenv COMPOSE_PROJECT_NAME "$PROJECT"
	setenv OTHOR_IMAGE "$EDITION_IMAGE"
	setenv OTHOR_SECRET_KEY "$(secret)"
	setenv POSTGRES_PASSWORD "${OLD_PASSWORD:-$(secret)}"
	if [ "$MODE" = local ]; then
		setenv OTHOR_DOMAIN othor.localhost
		setenv CADDYFILE Caddyfile.internal
		setenv OTHOR_SMTP_URL smtp://mailpit:1025
		setenv COMPOSE_PROFILES local
	else
		setenv OTHOR_DOMAIN "$DOMAIN"
		setenv CADDYFILE "$([ "${INTERNAL:-}" = 1 ] && echo Caddyfile.internal || echo Caddyfile)"
		setenv OTHOR_SMTP_URL "$SMTP"
	fi
	say "Wrote .env with new secrets (only you can read it)"
fi
DOMAIN=$(sed -n 's/^OTHOR_DOMAIN=//p' .env | head -1)

step "4/5 Starting Othor AI"
# The image registry can answer "Bad Gateway" for a moment: try the download three times.
n=1
until docker compose -f compose.selfhost.yml pull --quiet </dev/null; do
	[ "$n" -ge 3 ] && fail "couldn't download the images (the registry may be busy). Run the same command again in a few minutes; your settings are kept."
	say "The image download stopped; trying again ($((n + 1)) of 3)"
	n=$((n + 1)); sleep $((n * 10))
done
docker compose -f compose.selfhost.yml up -d </dev/null

step "5/5 Waiting until it answers"
i=0
until docker compose -f compose.selfhost.yml exec -T web python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).status == 200 else 1)" </dev/null >/dev/null 2>&1; do
	i=$((i + 1))
	if [ "$i" -gt 90 ]; then
		docker compose -f compose.selfhost.yml ps
		fail "it hasn't answered in 3 minutes. See: docker compose -f compose.selfhost.yml logs web migrate"
	fi
	sleep 2
done

# On a Mac, offer once to trust Caddy's own certificate, so the browser opens the page without a warning
TRUSTED=""
if [ "$MODE" = local ] && [ "$(uname -s)" = Darwin ] && need security && need openssl; then
	CA="$(pwd)/caddy-root.crt"
	j=0
	until docker compose -f compose.selfhost.yml exec -T caddy cat /data/caddy/pki/authorities/local/root.crt </dev/null > "$CA" 2>/dev/null && [ -s "$CA" ]; do
		j=$((j + 1)); [ "$j" -gt 15 ] && break; sleep 2
	done
	if [ -s "$CA" ]; then
		FP=$(openssl x509 -in "$CA" -noout -fingerprint -sha1 2>/dev/null | sed 's/.*=//; s/://g')
		if security find-certificate -a -Z -c "Caddy Local Authority" 2>/dev/null | grep -qi "$FP"; then
			TRUSTED=1
		elif ( : </dev/tty ) 2>/dev/null; then
			ask "Trust this install's certificate on this Mac, so the browser doesn't warn? macOS asks for your password once. [Y/n] "
			case "$REPLY" in
				n|N|no|No) ;;
				*) if security add-trusted-cert -r trustRoot -k "$HOME/Library/Keychains/login.keychain-db" "$CA" </dev/null; then
					TRUSTED=1; say "Trusted. Restart the browser if it was open on the page."
				else
					say "Not trusted; the browser will warn once."
				fi ;;
			esac
		fi
	fi
fi

say ""
say "Othor AI $VERSION is running."
say ""
say "  Open      https://$DOMAIN   and sign up: the first person creates the company and owns it."
if [ "$MODE" = local ]; then
	say "  Mail      http://localhost:8025   (the sign-up code and the Morning Brief land here)"
	[ -n "$TRUSTED" ] || say "  Your browser warns about the certificate once: it's Caddy's own, made for this computer."
fi
say "  Settings  $(pwd)/.env"
say "  Stop      cd $(pwd) && docker compose -f compose.selfhost.yml down"
say "  Guide     https://github.com/$REPO/blob/v$VERSION/docs/self-host.md"
}

main "$@"

#!/usr/bin/env bash
# Make the certificate that lets a phone install the app over https.
#
#   scripts/phone-cert.sh 192.168.1.20
#
# The address is this computer's on the home network: on Windows, the IPv4 address that
# `ipconfig` gives for the Wi-Fi or Ethernet adapter, also under WSL. It makes, in
# ~/.config/sports-tools/tls:
#
#   sports-tools-ca.crt  a certificate authority, to install on the phone
#   server.pem           the service's certificate, for --tls-cert
#   server-key.pem       its key, for --tls-key
#
# A certificate authority on a phone can vouch for any site the phone visits. This one's
# name constraints let it vouch for the one address and for no other address or name, and
# its own key is deleted once the service's certificate is signed, so nothing more can
# ever be signed with it. The certificates last a year. A new address, or a new year, needs a new run,
# and the phone the new authority. See "On a phone" in README.md for the other steps.
set -euo pipefail

usage="usage: scripts/phone-cert.sh ADDRESS   (this computer's IPv4 address, such as 192.168.1.20)"
[[ $# -eq 1 ]] || { echo "$usage" >&2; exit 2; }
address="$1"
octet='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
[[ "$address" =~ ^$octet\.$octet\.$octet\.$octet$ ]] || {
  echo "error: $address is not an IPv4 address. $usage" >&2
  exit 2
}
command -v openssl >/dev/null || { echo "error: openssl is not installed" >&2; exit 1; }

dir="$HOME/.config/sports-tools/tls"
for name in sports-tools-ca.crt server.pem server-key.pem; do
  if [[ -e "$dir/$name" ]]; then
    echo "error: $dir already holds $name. To make new certificates, delete" \
      "sports-tools-ca.crt, server.pem and server-key.pem there first, and remove the" \
      "old authority from the phone." >&2
    exit 1
  fi
done

umask 077
mkdir -p "$dir"
chmod 700 "$dir"
# An authority's key, overwritten where shred is at hand, then deleted.
forget_key() {
  if [[ -f "$1/ca-key.pem" ]]; then
    if command -v shred >/dev/null; then shred -u "$1/ca-key.pem"; else rm -f "$1/ca-key.pem"; fi
  fi
}
# A run that was killed before it finished left its working folder, and maybe a key.
for stale in "$dir"/.new.*/; do
  [[ -d "$stale" ]] || continue
  forget_key "$stale"
  rm -rf "$stale"
done
work="$(mktemp -d "$dir/.new.XXXXXX")"
trap 'forget_key "$work"; rm -rf "$work"' EXIT
cd "$work"

# openssl says little worth reading when it works, so its words show only when it fails.
quietly() {
  local out
  out="$("$@" 2>&1)" || { printf 'error: %s failed:\n%s\n' "$*" "$out" >&2; exit 1; }
}

curve=(-newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes)
quietly openssl req -x509 "${curve[@]}" -keyout ca-key.pem -out sports-tools-ca.crt -days 397 \
  -subj "/CN=Sports Tools local CA ($address only)" \
  -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
  -addext "keyUsage=critical,keyCertSign,cRLSign" \
  -addext "nameConstraints=critical,permitted;IP:$address/255.255.255.255,permitted;DNS:invalid"
# A constraint binds only the kinds of name it lists, so the authority permits the one
# address and, of names, only the reserved `invalid` (RFC 2606), which no site can have.
# The service's subject is not the address: openssl would check it as a name, and refuse.
quietly openssl req "${curve[@]}" -keyout server-key.pem -out server.csr -subj "/CN=Sports Tools"
printf '%s\n' "subjectAltName=IP:$address" "basicConstraints=critical,CA:FALSE" \
  "keyUsage=critical,digitalSignature" "extendedKeyUsage=serverAuth" >server.ext
quietly openssl x509 -req -in server.csr -CA sports-tools-ca.crt -CAkey ca-key.pem -CAcreateserial \
  -out server.pem -days 365 -extfile server.ext
quietly openssl verify -x509_strict -purpose sslserver -CAfile sports-tools-ca.crt server.pem

# The key goes before anything leaves the working folder.
forget_key "$work"
chmod 644 sports-tools-ca.crt server.pem
mv sports-tools-ca.crt server.pem server-key.pem "$dir/"

cat <<EOF
Made in $dir:
  sports-tools-ca.crt  install it on the phone as a CA certificate
  server.pem           for --tls-cert
  server-key.pem       for --tls-key; keep it on this computer

The authority vouches for $address only, and its key is deleted. Start the service with:

  scripts/serve.sh --host 0.0.0.0 --port 8443 --tls-cert $dir/server.pem --tls-key $dir/server-key.pem

then follow "On a phone" in README.md.
EOF

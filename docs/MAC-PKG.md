# KirOS app packaging

Only the standalone KirOS app belongs in this package. The matching KiraBridge
runtime is required. Neither the global launcher nor the Family registry belongs
to this installer. Do not copy a running app or install into a home directory.

Use a clean reviewed checkout. Record its full commit separately from the host
source commit and the KirOS commit in the host manifest. Obtain the host PKG
SHA-256 independently from its reviewed build evidence.

## Intel

Use the assigned serial Intel slot on the designated native iMac. Supply the
approved inputs to the following command as a regular user.

```sh
python3.11 -IB scripts/kiros_pkg.py --arch Intel \
  --input "$IN/KiraBridge-macOS-Intel.pkg" --sha256 "$HOST_SHA256" \
  --bridge "$BRIDGE_SHA" --kiros "$KIROS_SHA" --output "$NEW_DIR"
```

## Apple Silicon

Use only the manual GitHub workflow on main. The input is the public
KiraBridge-macOS-AppleSilicon.pkg attached to the approved host tag.
For RC111 the exact host tag is `macos-0.8.0rc111-arm64`. The Intel tag
`macos-0.8.0rc111-intel` belongs to the separate local track. The ARM
workflow requires the version in the expanded manifest to match the tag. Set
KIROS_ARM_PKG_APPROVAL for one dispatch to the colon-separated tuple
`mainSHA:hostTag:hostPackageSHA256:bridgeSHA:kirosSHA`. Check for an existing
approval and queued builds first. Remove only your own unchanged approval.
The workflow uploads a single Apple Silicon PKG for review.

## Acceptance and links

Verify the SHA-256 printed by the builder against the downloaded PKG.
The builder checks the host manifest, architecture, ad hoc code signature,
non-relocatable target, exact expanded contents and root/wheel BOM. Executables
and directories must be 0755 and resources 0644. The builder does not provide
Developer ID signing or notarization.

Before release, test the exact PKG on an isolated matching Mac with the same
host runtime. Save the existing app and compare the profile and registry
inventories before and after. Quit KirOS first. Check installation and upgrade,
the actual launch from /Applications as a standard user, access to the matching
runtime and restoration of the previous app. Record Gatekeeper results and
stop on failure. A successful expansion alone does not establish a working launch.

Only release the reviewed KirOS-macOS-Intel.pkg or KirOS-macOS-AppleSilicon.pkg
under its original name. Preserve prior published assets. After publication
run the following command with one --asset group per released architecture,
including any existing links. Use the approved digest, not a hash learned
from the download. Review both README files and generated SVGs together.

```sh
python3.11 -IB scripts/kiros_downloads.py --asset Intel "$TAG" "$PKG_SHA256"
python3.11 -IB scripts/check_readmes.py
```

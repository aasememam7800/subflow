#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The two installer names a release must carry, produced and checked in one place.

The product was renamed from SubFlow to Mihbar, and the installer's file name moved
with it. A copy installed before the rename runs an updater that only knows
``SubFlow4_Setup_vX.Y.Z.exe``. Publishing a release under the new name alone would leave
every one of those copies finding no asset it recognises: no update offered, no error the
person could act on.

So one installer ships under both names. This module is the only place that decides that,
and both places that touch it call it rather than repeating the rule:

    --produce DIR --version X   the build: copy the installer to the old name, then verify
    --verify DIR --version X    before publishing: check the artifact carries both

Both names are built from the version being published, and the version is an input, never
read out of the folder. A folder that happens to hold a matching pair from another build
is internally consistent and is still not the version being published, so resolving the
version from what is lying there is the defect this exists to prevent.

Four ways the pair can be wrong, and all of them stop the caller with exit code 1 and a
message naming the file:

    the new name for this version is absent
    the old name for this version is absent
    the old name is there but belongs to another build
    both names are there but the bytes differ

Nothing here warns and continues. A release missing the old name is the failure this
exists to prevent, so the only two outcomes are "both files, identical" and a nonzero
exit.
"""
import argparse
import hashlib
import os
import re
import shutil
import sys

NEW_TEMPLATE = "Mihbar4_Setup_v%s.exe"
OLD_TEMPLATE = "SubFlow4_Setup_v%s.exe"
_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _installers(folder, template):
    """Every file in the folder that matches one of the two names."""
    pattern = re.compile("^" + re.escape(template).replace("%s", "(.+)") + "$")
    found = []
    for name in sorted(os.listdir(folder)):
        match = pattern.match(name)
        if match and os.path.isfile(os.path.join(folder, name)):
            found.append((match.group(1), name))
    return found


def new_installers(folder):
    return _installers(folder, NEW_TEMPLATE)


def old_installers(folder):
    return _installers(folder, OLD_TEMPLATE)


def _missing(folder, wanted, counterpart, others, what):
    if others:
        return ("the %s is present but from another build: expected %s next to %s, found "
                "%s. A release must ship this build's installer under both names"
                % (what, wanted, counterpart,
                   ", ".join(os.path.join(folder, name) for _v, name in others)))
    return ("the %s is missing: expected %s next to %s. A copy installed before the rename "
            "only looks for the old name, so publishing without it leaves every existing "
            "installation unable to update" % (what, wanted, counterpart))


def problems(folder, version):
    """Everything wrong with this artifact's installer pair for `version`.

    Reads the folder only, so the tests can drive it with small directories instead of a
    Windows build.
    """
    version = str(version)
    if not _SEMVER.match(version):
        return ["the version to publish is not a stable X.Y.Z: %r" % (version,)]
    new_path = os.path.join(folder, NEW_TEMPLATE % version)
    old_path = os.path.join(folder, OLD_TEMPLATE % version)
    trouble = []
    if not os.path.exists(new_path):
        trouble.append(_missing(folder, new_path, old_path,
                                [item for item in new_installers(folder) if item[0] != version],
                                "new name"))
    if not os.path.exists(old_path):
        trouble.append(_missing(folder, old_path, new_path,
                                [item for item in old_installers(folder) if item[0] != version],
                                "old name"))
    if trouble:
        return trouble

    new_size, old_size = os.path.getsize(new_path), os.path.getsize(old_path)
    new_hash, old_hash = _digest(new_path), _digest(old_path)
    if new_size != old_size or new_hash != old_hash:
        return ["the two names are not the same installer: %s (%d bytes, sha256 %s) and "
                "%s (%d bytes, sha256 %s). One of them is not from this build"
                % (new_path, new_size, new_hash, old_path, old_size, old_hash)]
    return []


def produce(folder, version):
    """Copy the new-name installer to the old name, then check the pair like the release.

    Producing and verifying in one call means the build cannot emit the pair without
    proving it, and the check is the same code the publish step runs.
    """
    if not _SEMVER.match(str(version)):
        return ["the version to produce is not a stable X.Y.Z: %r" % (version,)]
    new_path = os.path.join(folder, NEW_TEMPLATE % version)
    old_path = os.path.join(folder, OLD_TEMPLATE % version)
    if not os.path.exists(new_path):
        return ["the installer this step copies is missing: %s" % new_path]
    shutil.copyfile(new_path, old_path)
    print("copied %s -> %s" % (new_path, old_path))
    return problems(folder, version)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--produce", metavar="DIR",
                        help="copy the new-name installer to the old name, then verify")
    action.add_argument("--verify", metavar="DIR",
                        help="verify the folder already carries both names")
    parser.add_argument("--version", required=True,
                        help="the version being built or published; both names come from it")
    args = parser.parse_args(argv)

    folder = args.produce or args.verify
    found = produce(folder, args.version) if args.produce else problems(folder, args.version)

    if found:
        for line in found:
            print("FAILED: " + line, file=sys.stderr)
        return 1
    for name in sorted(os.listdir(folder)):
        if name.endswith(".exe"):
            print("ok: %s" % os.path.join(folder, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())

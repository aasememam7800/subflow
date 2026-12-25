"""An export never writes over the file it read.

The export bar takes a folder and a naming template, and both are the person's
to type. The folder can be the folder the subtitle came from; the template can
reproduce the subtitle's own name. Where the two meet, the export's destination
is the file the window read its lines from, and the write replaces the person's
own subtitle with the rows in the window. There is no copy of that file to put
back.

So the export asks this module first and refuses when the destination is the
source. It refuses rather than writing a renamed file beside it: a second file,
named by a rule the person did not choose, is not obviously the export they
asked for, and the file they can still open is the one that matters.

The question is about the file, not the string. The same file arrives under two
names in ordinary ways, and each of them is a way this happens in practice:

- a symlink: `exports/talk.srt` pointing at `subs/talk.srt`. Resolving both
  names catches it; comparing the strings never does.
- a case difference on Windows: `C:\\Subs\\Talk.srt` and `c:\\subs\\talk.srt`
  are one file. `os.path.normcase` folds them, and it folds nothing anywhere
  else, which is why that half cannot be shown on a machine that does not fold
  case.
- a relative path against an absolute one: `talk.srt` typed while the process
  stands in that folder.
- a directory reached through a junction or a short name on Windows: both are
  resolved by `os.path.realpath` before anything is compared.

What this does not do, said here so nobody reads more into it:

- it does not catch a hard link to the subtitle. Two names, one inode, and
  nothing in either name says so; a write through the link would change the
  source's content, which is the same loss by another route. Detecting it means
  asking the filesystem, and there is no test here that would fail if that
  check were removed, so the check is not here pretending to be covered.
- it does not stop a different file in the same folder being overwritten, and
  it does not choose a better name for the export. Refusing is the whole of the
  rule.
"""
import os


class SourceIsTheDestination(ValueError):
    """The export would write over the file it read, and it will not.

    Carries both names as they were given, and the resolved name they share, so
    the caller can say which file it protected without working it out again.
    """

    def __init__(self, source, destination):
        self.source = str(source or "")
        self.destination = str(destination or "")
        self.resolved = resolved(self.source)
        super(SourceIsTheDestination, self).__init__(
            "the export's destination is the file it read: %s" % (self.resolved,))


def resolved(path):
    """The one name for a path on this machine: absolute, links followed, case folded."""
    if not path:
        return ""
    full = os.path.abspath(os.path.expanduser(str(path)))
    return os.path.normcase(os.path.realpath(full))


def same_file(first, second):
    """True when both names resolve to one file.

    Resolving the names needs neither file to exist, so a destination that is a
    symlink to the source is caught before anything is written.
    """
    if not first or not second:
        return False
    return resolved(first) == resolved(second)


def check(source, destination):
    """Return the destination, or raise because writing it would replace the source.

    Callers use this rather than `same_file` so the refusal cannot become a
    warning by accident: there is one answer, and it is the exception.
    """
    if same_file(source, destination):
        raise SourceIsTheDestination(source, destination)
    return destination


class OutsideTheFolder(ValueError):
    """The destination is not inside the output folder, and the export will not write it.

    The template is the person's to type, and a template with a separator or a
    `..` in it used to resolve wherever it liked - beside the video, in the
    folder above, anywhere the process could write. This is the backstop: even
    if a name arrives unsanitised, the write only happens inside the folder the
    person chose.
    """

    def __init__(self, destination, folder):
        self.destination = str(destination or "")
        self.folder = str(folder or "")
        self.resolved = resolved(self.destination)
        super(OutsideTheFolder, self).__init__(
            "the export's destination is outside the output folder: %s" % (self.resolved,))


def inside(destination, folder):
    """True when the destination is the folder itself or something under it."""
    if not destination or not folder:
        return False
    target = resolved(destination)
    root = resolved(folder)
    if not root:
        return False
    return target == root or target.startswith(root.rstrip(os.sep) + os.sep)


def check_folder(destination, folder):
    """Return the destination, or raise because it is outside the folder."""
    if not inside(destination, folder):
        raise OutsideTheFolder(destination, folder)
    return destination


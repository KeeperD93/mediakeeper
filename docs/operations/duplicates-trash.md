# The trash

What you delete from the Duplicates page waits in a trash, 30 days unless
you choose otherwise, and can be put back from there. So does what you
delete or replace from the new version of the Media Manager, which can also
undo it. The previous version of that page has no trash: what it deletes is
gone.

## Where it is

Each media folder of the settings has its own, `.mediakeeper-trash`, made
the first time it is needed. A file goes there by changing its name, on the
same disk: it is immediate, and **the space is only freed when the file
leaves the trash**.

Emby skips it: its name starts with a dot, and two files inside say so
again (`.ignore`, `.embyignore`). A file leaves Emby at its next library
scan, and comes back the same way once put back.

```
<media folder>/.mediakeeper-trash/
  days.json              the days counted for each file, and its delay
  <32 letters and digits>/
    card.json            where the file comes from
    content/             the file, and what goes with it: subtitles, pictures,
                         or a whole folder
```

Nothing of it is in the database. Restoring an older backup, or installing
MediaKeeper again, forgets no file; a disk you unplug takes its trash with
it, and brings it back.

The number of days is a setting, which a new installation does not know yet.
The files already counted once keep the delay they had, until you choose one
or restore a backup.

## When it empties

The task "Empty the trash" runs once a day. It counts one
day at most at each run, whatever the clock of the server says: a server
that was off keeps the files longer, and a clock that jumps years ahead takes
them no sooner than a day or two.

A file deleted from the Duplicates page leaves only while a version that was
kept is still at its place, whole and of the same size. When none is, it may
be the last one you have: it waits, the page says so, and you decide. So it does when you move that
version to another folder, take a track out of it or put a better one in its
stead. Renamed in its folder, it is found again by its size and its date, as
long as it is the only video there to have both.

What you deleted or replaced from the Media Manager leaves at the end of its
days in any case: you asked for that very file to go, and no other version
is looked for.

On [a second instance](../deployment/README.md#a-second-instance-to-try-things-on)
the task does not run.

## When a file cannot go to the trash

It then keeps its place, and the page says why. In all these cases but the
last one, "Delete right away" still works: it needs no trash.

- **No media folder on the disk of the file.** The trash is at the top of a
  media folder of the settings, and a file never changes disk: if
  `/media` is a media folder and `/media/movies` is another disk, or a
  mount of its own, add `/media/movies` to the media folders too.
- **MediaKeeper may not create a folder there.** It needs to write at the
  top of the media folder, not only in the folder of the film.
- **A pool of disks that refuses to make a folder on the disk of the file**
  (mergerfs with a policy that keeps existing paths, such as `epmfs`):
  another policy lets the trash work.
- **MediaKeeper may not take the file out of its folder.** Deleting it for
  good is refused too: give MediaKeeper the right to write in that folder.

## By hand

- **Take a file back without MediaKeeper**: move it out of `content`, then
  delete its folder in the trash, or take its line off the list in the page,
  an hour after it went there or later: no file is deleted.
- **Before you remove a media folder from the settings**: put its files
  back, or empty its trash. MediaKeeper no longer looks into a folder you
  removed, and its files stay there until you add it again.

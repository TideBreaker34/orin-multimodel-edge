# Nightly git backups

One systemd timer runs a script over a list of `name|source|mode|lean|remote` targets. For each:

1. Prepare a candidate commit from the source (read-only): credential files dropped by
   name, contents scanned for secret-shaped values, files over 100 MB refused, a manifest
   of INCLUDED/EXCLUDED written into the commit.
2. If nothing changed, stop: the remote stays where it is.
3. Gates: fast-forward of the last published commit; deletes no existing path; verifier
   passes; remote unchanged since we looked.
4. `git push --atomic` of the verified commit, never `--force`, over SSH with a dedicated key,
   `BatchMode=yes` and `StrictHostKeyChecking=yes`.
5. `ls-remote` must show exactly the new commit; only then is the local ref promoted.

A target that fails is skipped and reported; the others continue. Remotes are private, and
for some targets the script also checks with the GitHub API that the repository is private before pushing.

# Modernization Phase 2: Standalone Core + Map Lock

## Scope

The first open-source standalone profile selects the portable application core
and the optional Map Picker. It targets Windows x86_64 with CPython 3.12 through
Python Deployment Builder's `uv_managed` backend. This profile does not replace
the existing ArcGIS Pro-enhanced deployment workflow.

The authoritative lock is `uv.lock`, generated through PDB's explicit
developer-preparation workflow with uv 0.12.5 and verified unchanged with
CPython 3.12.14. Its SHA-256 is:

```text
3C146C776481D27A2F8E11B040D679A1F96F085F427E9823C7CAA7012ED548FD
```

This is a byte-level SHA-256 of the checked-out lock. The repository's
`.gitattributes` forces `uv.lock` to LF with `uv.lock text eol=lf`, so Git
materializes the same bytes even when Windows `core.autocrlf` settings differ.
The explicit checkout policy was added after the first standalone
release-candidate generation attempt correctly stopped on a CRLF-induced hash
mismatch.

### Existing Windows checkouts

`.gitattributes` controls future materialization, but Git may not rewrite an
unchanged `uv.lock` that an existing Windows worktree checked out before this
policy. Such a worktree can remain at 661,617 bytes with 3,080 CRLF sequences
after pulling the attribute even though `git status` is clean. Release-candidate
preflight must therefore hash the raw working-tree bytes rather than infer byte
integrity from Git status.

Before refreshing an affected lock, protect genuine dependency work by running:

```console
git status --porcelain -- uv.lock
git diff -- uv.lock
git diff --cached -- uv.lock
```

Do not force-refresh `uv.lock` if these commands show intentional local
dependency changes; resolve or preserve those changes first. If the lock is
clean and its raw SHA-256 is the known legacy CRLF hash
`9D9D922A4F740A9528495295BEED5D6EE0282BA3D7D64121A7DA9B8E346C2B7F`,
rematerialize only that indexed path through the current attributes:

```console
git rm --cached -- uv.lock
git restore --source=HEAD --staged --worktree -- uv.lock
```

The refreshed file must be 658,537 bytes with no CRLF sequences and SHA-256
`3C146C776481D27A2F8E11B040D679A1F96F085F427E9823C7CAA7012ED548FD`.
The first command is intentionally not forced; the safety inspection remains a
required precondition.

### Release-candidate lock preflight

Before PDB generation:

1. Require a clean repository and inspect the raw `uv.lock` SHA-256.
2. If it is
   `3C146C776481D27A2F8E11B040D679A1F96F085F427E9823C7CAA7012ED548FD`,
   continue normally.
3. If it is the known legacy CRLF hash
   `9D9D922A4F740A9528495295BEED5D6EE0282BA3D7D64121A7DA9B8E346C2B7F`
   and the three safety checks above show no intentional lock changes, run the
   two-command one-file remediation and hash the raw bytes again.
4. Require the final canonical SHA-256 before generation.
5. For any other hash, stop. Do not normalize or overwrite an unexplained lock
   mismatch; it may be a real integrity failure.

This distinguishes a known legacy checkout representation from arbitrary lock
content changes.

## Selected Dependency Graph

PDB synchronization selects `--extra map --no-dev`. The direct Windows/Python
3.12 graph is:

- Pillow 12.3.0
- NumPy 2.5.2
- pyproj 3.7.2
- PyMuPDF 1.28.2
- pywebview 6.2.1

The selected transitive graph also contains certifi 2026.7.22, bottle 0.13.4,
proxy-tools 0.1.0, pythonnet 3.1.0, clr-loader 0.3.1, cffi 2.1.1, pycparser
3.0, and typing-extensions 4.16.0.

uv uses universal lock semantics, so the lock records packages for unselected
optional extras as well. Package presence in `uv.lock` is not equivalent to
selection during synchronization. The core + map sync does not select the
ArcGIS API for Python, GDAL, ArcPy, or development dependencies.

## External Runtime And Artifact Policies

Microsoft Edge WebView2 remains an external Windows runtime for the Map Picker.
PDB detects and reports it but does not install it automatically, and its
absence does not make the core application unusable.

PyPI provides `proxy-tools==0.1.0` only as a source distribution. End-user
source builds remain prohibited: PDB synchronizes with `--no-build`, omits that
package from normal index installation, and requires the explicitly reviewed
`proxy_tools-0.1.0-py3-none-any.whl` developer artifact. The wheel is not stored
in this repository.

## Readiness Boundary

After lock adoption, PDB planning advances from `BLOCKED_PENDING_LOCKFILE` to
`BLOCKED_PENDING_DEVELOPER_ARTIFACT`. Supplying the reviewed proxy-tools wheel
explicitly satisfies that generation-time gate; it is not encoded as permission
to build the PyPI source distribution.

This phase establishes a reproducible dependency graph. It does not claim that
the standalone kit has passed runtime validation, human GUI acceptance, or
release acceptance.

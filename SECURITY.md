# Security policy

## Supported versions

Only the latest release on `main` receives fixes while the project is
experimental (0.x).

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's
"Report a vulnerability" flow on this repository (Security tab), not in a
public issue. Include a minimal synthetic diff that reproduces the problem;
never attach participant data, credentials or proprietary code.

## Trust boundaries

- The scanner reads a diff as data. It does not execute R or Python from the
  patch and does not open paths named inside the patch.
- Policy files, waivers and baselines are trusted reviewer input. In CI,
  load them from the base revision, never from the pull-request head, so an
  author cannot weaken their own review. The GitHub Actions in this
  repository do this by default when a `base` revision is supplied.
- Reports redact file paths by default. `--sarif-paths` and `--local-index`
  opt into path disclosure; treat their output as sensitive.
- Checksums detect changes relative to a trusted manifest; they do not
  prove authorship and are not an electronic signature.

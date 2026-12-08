# my-devsecops-project

A reusable GitHub Actions pipeline that builds, tests, and scans an
application. The application keeps one small workflow file, and the pipeline
logic stays here.

## What it checks

| Stage | What runs |
| --- | --- |
| Initialization | Checks the inputs, pipeline files, YAML, and that actions are pinned |
| Build and test | Builds, tests, and packages the application |
| Security scan | Gitleaks (secrets), CodeQL (code), dependency review and OSV-Scanner (dependencies) |
| Image build | Builds the image and scans it with Trivy, when `image-context` is set |
| Deploy | Off by default; runs only after every other stage passes |

Publishing an image, publishing a release, and deleting old workflow runs are
optional and separate.

## Supported language stacks

| Stack | Boilerplate | Default version | Default build and test | CodeQL |
| --- | --- | --- | --- | --- |
| Node.js (JavaScript, TypeScript) | `.github/boilerplate/node/` | 22 | `npm run build`, `npm test` | `javascript-typescript` |
| Python | `.github/boilerplate/python/` | 3.12 | `python -m build`, `unittest` | `python` |
| Container image only | `.github/boilerplate/container/` | None | Builds the `Dockerfile`, no tests | Off |

Change the version and commands with the workflow inputs. Other languages, such
as Java, Go, or .NET, have no boilerplate or runtime setup. They can use the
`container` stack if the `Dockerfile` does the whole build.

## Use it in an application

1. Choose a stack above and copy the `.github` folder inside its boilerplate
   folder to the root of the application.
2. Add the files the stack needs, and set the workflow inputs to match the
   application. The [mapping guide](GUIDE/DEVSECOPS/MAPPING-GUIDE.md) lists the
   files in section 7 and the inputs in section 3.
3. From this repository, install the test requirements (see below) and run
   `python scripts/check_caller.py <path to the application>` until it passes.
4. In GitHub, add a branch ruleset that requires pull requests.

The boilerplate calls this repository at `@main`, so a change merged here
applies to the application's next run. To control updates yourself, replace
`main` with a reviewed full commit SHA. Section 8 of the guide records the risk.

The `container` stack starts with tests and CodeQL off. Turn them on if the
repository holds source code.

## Change the pipeline

`main` is the only long-lived branch, and it changes only through pull
requests. Add an entry to [CHANGELOG.md](CHANGELOG.md) with every change, and
run the tests:

```text
python -m pip install --require-hashes -r tests/requirements.txt
python -m unittest discover -s tests -v
```

`.github/workflows/ci.yml` also runs the sample application in `POC/python`
through the pipeline, with deployment disabled.

The [mapping guide](GUIDE/DEVSECOPS/MAPPING-GUIDE.md) is the full reference:
files, call chain, inputs, permissions, stage behavior, and known limits.

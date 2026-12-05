# my-devsecops-project

Security-focused reusable GitHub Actions pipeline.

`GUIDE/DEVSECOPS/MAPPING-GUIDE.md` documents the file map, call chain, inputs,
permissions, stage behavior, onboarding steps, and known limits.

Run the script, policy, and documentation tests with:

```text
python -m pip install --require-hashes -r tests/requirements.txt
python -m unittest discover -s tests -v
```

The Python pipeline POC is in `POC/python`. `.github/workflows/ci.yml` runs it
through the orchestrator with deployment disabled.

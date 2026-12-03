# Jenkins CI and controlled deployment

The repository Jenkinsfile now performs these stages:

1. Checkout the selected Git branch.
2. Create/use a project-local `.venv`.
3. Install the base requirements into that environment.
4. Compile the application modules.
5. Run the pytest suite.
6. Build and archive a versioned `dist/RescueIQ-<BUILD_NUMBER>.zip` artifact.

## Deployment is opt-in

The `DEPLOY_TO_WINDOWS` build parameter defaults to `false`. Keep it disabled until a deployment owner has supplied and reviewed a Windows deployment script.

When deployment is approved:

- Configure `RESCUEIQ_DEPLOY_SCRIPT` in the Jenkins agent environment or managed Jenkins configuration. Do not commit credentials or secrets into the script or repository.
- The script receives `-Artifact` and `-BuildNumber` arguments.
- It must validate the artifact, deploy into a versioned release directory, preserve the previous working release, restart only the explicitly configured RescueIQ service/process, check the application's readiness endpoint, and roll back if readiness fails.
- It must not stop arbitrary processes based only on a port number.
- Configure the WSGI web service and escalation worker separately. For SQLite, run only one escalation worker.
- Inject `SECRET_KEY`, admin bootstrap credentials, PostgreSQL credentials and Redis credentials through a secret manager or protected service environment.

The repository cannot verify the actual Windows service, scheduled task, reverse proxy, DNS, TLS certificate, firewall or Jenkins agent configuration. Therefore the pipeline does not assume those resources exist and does not deploy automatically.

## Local CI commands

```cmd
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m compileall -q app.py butterfly_engine.py drone_rescue.py worker.py wsgi.py
python -m pytest -q
```

For the optional ML-enabled profile, install `requirements-ml.txt` and run the test suite again. PostgreSQL migration/runtime checks are exercised in GitHub Actions with PostgreSQL 16.

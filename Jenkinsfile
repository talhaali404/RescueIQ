pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    parameters {
        booleanParam(
            name: 'DEPLOY_TO_WINDOWS',
            defaultValue: false,
            description: 'Deploy only when an approved Windows deployment script is configured.'
        )
    }

    environment {
        VENV = '.venv'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Install Dependencies') {
            steps {
                bat '''
                    python --version
                    if not exist "%VENV%\\Scripts\\python.exe" python -m venv "%VENV%"
                    "%VENV%\\Scripts\\python.exe" -m pip install --upgrade pip
                    "%VENV%\\Scripts\\python.exe" -m pip install -r requirements.txt
                '''
            }
        }

        stage('Validate') {
            steps {
                bat '"%VENV%\\Scripts\\python.exe" -m compileall -q app.py butterfly_engine.py drone_rescue.py worker.py wsgi.py'
            }
        }

        stage('Test') {
            steps {
                bat '"%VENV%\\Scripts\\python.exe" -m pytest -q'
            }
        }

        stage('Package') {
            steps {
                bat '''
                    if exist dist rmdir /s /q dist
                    mkdir dist
                    powershell -NoProfile -Command "Compress-Archive -Path app.py,butterfly_engine.py,drone_rescue.py,worker.py,wsgi.py,templates,static,requirements.txt,requirements-ml.txt,requirements-postgres.txt,migrations,scripts,docs -DestinationPath ('dist\\RescueIQ-' + $env:BUILD_NUMBER + '.zip') -Force"
                '''
                archiveArtifacts artifacts: 'dist/RescueIQ-*.zip', fingerprint: true
            }
        }

        stage('Optional Windows Deployment') {
            when {
                expression { return params.DEPLOY_TO_WINDOWS }
            }
            steps {
                script {
                    if (!env.RESCUEIQ_DEPLOY_SCRIPT?.trim()) {
                        error('Set RESCUEIQ_DEPLOY_SCRIPT in Jenkins credentials/environment to an approved deployment script. No process will be stopped automatically.')
                    }
                }
                bat '''
                    powershell -NoProfile -ExecutionPolicy Bypass -File "%RESCUEIQ_DEPLOY_SCRIPT%" -Artifact "%WORKSPACE%\\dist\\RescueIQ-%BUILD_NUMBER%.zip" -BuildNumber "%BUILD_NUMBER%"
                '''
            }
        }
    }

    post {
        always {
            echo 'RescueIQ CI pipeline finished. Deployment is opt-in and delegated to an explicitly configured deployment script.'
        }
    }
}

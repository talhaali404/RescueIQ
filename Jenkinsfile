
pipeline {
    agent any

    stages {
        stage('Checkout') {
            steps {
                echo 'Getting RescueIQ source code...'
                checkout scm
            }
        }

        stage('Install Dependencies') {
            steps {
                bat '''
                    python --version
                    python -m pip install --upgrade pip
                    if exist requirements.txt (
                        python -m pip install -r requirements.txt
                    )
                '''
            }
        }

        stage('Validate Application') {
            steps {
                bat '''
                    python -m compileall -q .
                '''
            }
        }

        stage('Testing') {
            steps {
                bat '''
                    python -m pytest -q
                '''
            }
        }

        stage('Build Complete') {
            steps {
                echo 'RescueIQ pipeline completed successfully!'
            }
        }
    }
}

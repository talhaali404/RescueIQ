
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
            python -m pip install pytest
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


stage('Deploy RescueIQ') {
    steps {
        bat '''
            if not exist "C:\\RescueIQ-Deploy" mkdir "C:\\RescueIQ-Deploy"

            robocopy . "C:\\RescueIQ-Deploy" /E /XD .git .venv venv __pycache__ tests /XF rescueiq.db .env

            if %ERRORLEVEL% GEQ 8 exit /b 1
            exit /b 0
        '''

        bat '''
            cd /d C:\\RescueIQ-Deploy
            python -m pip install -r requirements.txt
        '''

        echo 'RescueIQ deployed successfully!'
    }
}


        stage('Build Complete') {
            steps {
                echo 'RescueIQ pipeline completed successfully!'
            }
        }
    }
}

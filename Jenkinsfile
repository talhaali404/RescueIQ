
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
                bat 'python -m compileall -q .'
            }
        }

        stage('Testing') {
            steps {
                bat 'python -m pytest -q'
            }
        }

        stage('Deploy RescueIQ') {
            steps {
                bat '''
                    if not exist "D:\\RescueIQ-Deploy" mkdir "D:\\RescueIQ-Deploy"

                    robocopy . "D:\\RescueIQ-Deploy" /E /XD .git .venv venv __pycache__ tests /XF rescueiq.db .env

                    if %ERRORLEVEL% GEQ 8 exit /b 1
                    exit /b 0
                '''

                bat '''
                    cd /d D:\\RescueIQ-Deploy
                    python -m pip install -r requirements.txt
                '''
            }
        }

stage('Check Jenkins User') {
    steps {
        bat '''
            whoami
            echo %USERPROFILE%
            where python
        '''
    }
}


stage('Start RescueIQ') {
    steps {
        bat '''
            if not exist "D:\\RescueIQ-Deploy\\logs" mkdir "D:\\RescueIQ-Deploy\\logs"

            powershell -NoProfile -Command "$p = Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction SilentlyContinue; if ($p) { $p | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { Stop-Process -Id $_ -Force } }"

            powershell -NoProfile -Command "Start-Process -FilePath 'C:\\Users\\hp\\AppData\\Local\\Python\\bin\\python.exe' -ArgumentList 'app.py' -WorkingDirectory 'D:\\RescueIQ-Deploy' -WindowStyle Hidden -RedirectStandardOutput 'D:\\RescueIQ-Deploy\\logs\\app.log' -RedirectStandardError 'D:\\RescueIQ-Deploy\\logs\\error.log'"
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

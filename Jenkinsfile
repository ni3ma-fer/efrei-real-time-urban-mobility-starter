// Pipeline CI/CD : Real-Time Urban Mobility Intelligence
// Checkout → Préparation → Tests → Analyse SonarQube → Quality Gate → Build Docker
// → Publication Docker Hub → Déploiement K3s → Vérification
// Documentation : docs/ci-cd.md

def COMPONENTS = ['api', 'etl', 'dashboard']

pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20'))
        timeout(time: 45, unit: 'MINUTES')
    }

    // Jenkins tourne en local : GitHub ne peut pas l'appeler (pas de webhook),
    // il scrute donc le dépôt toutes les 2 minutes.
    triggers {
        pollSCM('H/2 * * * *')
    }

    environment {
        REGISTRY = "${env.DOCKERHUB_NAMESPACE ?: 'naimfer'}"
        PIP_DISABLE_PIP_VERSION_CHECK = '1'
        // Cache pip dans le volume Jenkins : la préparation passe de ~3 min à quelques secondes.
        PIP_CACHE_DIR = "${env.JENKINS_HOME}/.cache/pip"
        PYTHONDONTWRITEBYTECODE = '1'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_SHORT = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
                    env.APP_VERSION = sh(returnStdout: true,
                            script: "sed -n 's/^__version__ = \"\\(.*\\)\"/\\1/p' mobility/__init__.py").trim()
                    // Tag immuable : version applicative + commit (ex. 1.0.0-66b7d6d)
                    env.IMAGE_TAG = "${env.APP_VERSION}-${env.GIT_SHORT}"
                    currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.IMAGE_TAG}"
                }
                echo "Version ${env.APP_VERSION}, commit ${env.GIT_COMMIT}, images taguées ${env.IMAGE_TAG}"
            }
        }

        stage('Préparation') {
            steps {
                sh '''
                    python3 --version
                    python3 -m venv .venv
                    .venv/bin/pip install --quiet -r requirements/dev.txt
                    mkdir -p reports
                '''
            }
        }

        stage('Tests') {
            steps {
                // --cov-fail-under (via .coveragerc) fait échouer l'étape sous 80 % de couverture.
                sh '.venv/bin/pytest --cov --cov-report=term --cov-report=xml:reports/coverage.xml --junitxml=reports/junit.xml'
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'reports/junit.xml'
                    recordCoverage(tools: [[parser: 'COBERTURA', pattern: 'reports/coverage.xml']],
                                   sourceCodeRetention: 'NEVER')
                }
            }
        }

        stage('Analyse SonarQube') {
            steps {
                withSonarQubeEnv('sonarqube') {
                    sh 'sonar-scanner -Dsonar.projectVersion=$IMAGE_TAG -Dsonar.scm.revision=$GIT_COMMIT'
                }
            }
        }

        stage('Quality Gate') {
            steps {
                // Bloquant : couverture < 80 %, duplication > 3 %, bug ou vulnérabilité → pipeline arrêté.
                timeout(time: 10, unit: 'MINUTES') {
                    waitForQualityGate abortPipeline: true
                }
            }
        }

        stage('Build Docker') {
            steps {
                script {
                    def buildDate = sh(returnStdout: true, script: 'date -u +%Y-%m-%dT%H:%M:%SZ').trim()
                    COMPONENTS.each { component ->
                        sh """
                            docker build \
                              -f docker/${component}.Dockerfile \
                              --build-arg VERSION=${env.IMAGE_TAG} \
                              --build-arg VCS_REF=${env.GIT_COMMIT} \
                              --build-arg BUILD_DATE=${buildDate} \
                              -t ${env.REGISTRY}/mobility-${component}:${env.IMAGE_TAG} \
                              -t ${env.REGISTRY}/mobility-${component}:latest \
                              .
                        """
                    }
                }
            }
        }

        stage('Publication Docker Hub') {
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub',
                                                  usernameVariable: 'DOCKERHUB_USER',
                                                  passwordVariable: 'DOCKERHUB_TOKEN')]) {
                    sh 'echo "$DOCKERHUB_TOKEN" | docker login -u "$DOCKERHUB_USER" --password-stdin'
                }
                script {
                    try {
                        COMPONENTS.each { component ->
                            sh "docker push ${env.REGISTRY}/mobility-${component}:${env.IMAGE_TAG}"
                            sh "docker push ${env.REGISTRY}/mobility-${component}:latest"
                        }
                    } finally {
                        sh 'docker logout'
                    }
                }
            }
        }

        stage('Déploiement K3s') {
            when {
                environment name: 'K8S_DEPLOY_ENABLED', value: 'true'
            }
            steps {
                script { env.DEPLOY_STARTED = 'true' }
                sshagent(credentials: ['k8s-vm-ssh']) {
                    sh 'ci/scripts/deploy.sh'
                }
            }
        }

        stage('Vérification') {
            when {
                environment name: 'K8S_DEPLOY_ENABLED', value: 'true'
            }
            steps {
                sshagent(credentials: ['k8s-vm-ssh']) {
                    sh 'ci/scripts/verify.sh'
                }
            }
        }
    }

    post {
        failure {
            echo 'Échec : consulter l\'étape en rouge (tests, Quality Gate, build ou déploiement).'
            script {
                // Rollback automatique : si le déploiement ou la vérification échoue, on revient
                // à la dernière release saine. Le build reste en échec (signal pour l'équipe).
                if (env.DEPLOY_STARTED == 'true') {
                    echo "Échec après le début du déploiement : rollback automatique (release ${env.IMAGE_TAG} écartée)"
                    try {
                        sshagent(credentials: ['k8s-vm-ssh']) {
                            sh "ci/scripts/rollback.sh previous ${env.IMAGE_TAG}"
                        }
                    } catch (err) {
                        echo "Rollback automatique en échec : ${err}. Intervention manuelle : docs/rollback.md"
                    }
                }
            }
        }
        success {
            echo "Images publiées : ${env.REGISTRY}/mobility-{api,etl,dashboard}:${env.IMAGE_TAG}"
        }
        cleanup {
            // Supprime les images locales du build pour ne pas remplir le disque de l'hôte.
            script {
                COMPONENTS.each { component ->
                    sh "docker image rm ${env.REGISTRY}/mobility-${component}:${env.IMAGE_TAG} 2>/dev/null || true"
                }
            }
            cleanWs(deleteDirs: true, disableDeferredWipeout: true)
        }
    }
}

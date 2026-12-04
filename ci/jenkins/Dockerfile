# Jenkins du projet : configuration entièrement déclarative (Configuration as Code).
# Outils embarqués pour le pipeline :
#   - Python 3.13 (Debian 13) : préparation de l'environnement et tests ;
#   - client Docker + buildx : construction et publication des images via le socket de l'hôte ;
#   - sonar-scanner : analyse SonarQube ;
#   - client SSH : déploiement sur la VM K3s (kubectl est exécuté sur la VM).
FROM docker:29.10-cli AS docker-cli

FROM jenkins/jenkins:2.580.3-lts-jdk21

ARG SONAR_SCANNER_VERSION=8.5.0.16571

USER root

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv python3-pip unzip openssh-client curl \
 && rm -rf /var/lib/apt/lists/*

COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx

# sonar-scanner sans JRE embarqué : il utilise le JDK 21 de l'image Jenkins.
RUN curl -fsSL -o /tmp/scanner.zip \
      "https://binaries.sonarsource.com/Distribution/sonar-scanner-cli/sonar-scanner-cli-${SONAR_SCANNER_VERSION}.zip" \
 && unzip -q /tmp/scanner.zip -d /opt \
 && ln -s "/opt/sonar-scanner-${SONAR_SCANNER_VERSION}" /opt/sonar-scanner \
 && ln -s /opt/sonar-scanner/bin/sonar-scanner /usr/local/bin/sonar-scanner \
 && rm /tmp/scanner.zip

USER jenkins

# Plugins installés à la construction de l'image (versions compatibles résolues par jenkins-plugin-cli).
COPY --chown=jenkins:jenkins plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt

COPY --chown=jenkins:jenkins casc.yaml /usr/share/jenkins/casc.yaml
# Suffixe .override : le script est recopié à chaque démarrage (mise à jour du token SonarQube).
COPY --chown=jenkins:jenkins init.groovy.d/10-sonar-credential.groovy \
     /usr/share/jenkins/ref/init.groovy.d/10-sonar-credential.groovy.override
COPY --chown=jenkins:jenkins init.groovy.d/20-k8s-ssh-credential.groovy \
     /usr/share/jenkins/ref/init.groovy.d/20-k8s-ssh-credential.groovy.override

ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Duser.timezone=Europe/Paris" \
    CASC_JENKINS_CONFIG=/usr/share/jenkins/casc.yaml

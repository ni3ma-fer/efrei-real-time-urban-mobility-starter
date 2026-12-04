// Crée ou met à jour le credential « sonar-token » à partir de la variable SONAR_TOKEN.
// Fait par script plutôt que par JCasC : un bloc « credentials » JCasC remplacerait
// à chaque rechargement les credentials saisis dans l'interface (Docker Hub, SSH).
import com.cloudbees.plugins.credentials.CredentialsScope
import com.cloudbees.plugins.credentials.SystemCredentialsProvider
import com.cloudbees.plugins.credentials.domains.Domain
import hudson.util.Secret
import org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl

def token = System.getenv('SONAR_TOKEN')
if (!token) {
    println('[init] SONAR_TOKEN absent : credential sonar-token non créé')
    return
}

def store = SystemCredentialsProvider.getInstance().getStore()
def domain = Domain.global()
def wanted = new StringCredentialsImpl(CredentialsScope.GLOBAL, 'sonar-token',
        'Token d\'analyse SonarQube (généré par ci/bootstrap.py)', Secret.fromString(token))
def existing = store.getCredentials(domain).find { it.id == 'sonar-token' }
if (existing == null) {
    store.addCredentials(domain, wanted)
    println('[init] credential sonar-token créé')
} else if (existing.secret.plainText != token) {
    store.updateCredentials(domain, existing, wanted)
    println('[init] credential sonar-token mis à jour')
}

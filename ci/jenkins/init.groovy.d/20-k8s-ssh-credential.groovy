// Crée ou met à jour le credential « k8s-vm-ssh » (clé SSH de déploiement Jenkins -> VM K3s)
// à partir du fichier monté en lecture seule (ci/secrets/, jamais versionné).
import com.cloudbees.jenkins.plugins.sshcredentials.impl.BasicSSHUserPrivateKey
import com.cloudbees.plugins.credentials.CredentialsScope
import com.cloudbees.plugins.credentials.SystemCredentialsProvider
import com.cloudbees.plugins.credentials.domains.Domain

def keyPath = System.getenv('K8S_SSH_KEY_FILE') ?: '/run/secrets/ci/k8s_deploy_ed25519'
def keyFile = new File(keyPath)
if (!keyFile.exists()) {
    println("[init] ${keyPath} absent : credential k8s-vm-ssh non créé")
    return
}

def user = System.getenv('K8S_SSH_USER') ?: 'ubuntu'
def key = keyFile.text
def store = SystemCredentialsProvider.getInstance().getStore()
def domain = Domain.global()
def wanted = new BasicSSHUserPrivateKey(CredentialsScope.GLOBAL, 'k8s-vm-ssh', user,
        new BasicSSHUserPrivateKey.DirectEntryPrivateKeySource(key), null,
        'Clé de déploiement vers la VM K3s (ci/secrets/k8s_deploy_ed25519)')
def existing = store.getCredentials(domain).find { it.id == 'k8s-vm-ssh' }
if (existing == null) {
    store.addCredentials(domain, wanted)
    println('[init] credential k8s-vm-ssh créé')
} else if (existing.privateKeys != [key] || existing.username != user) {
    store.updateCredentials(domain, existing, wanted)
    println('[init] credential k8s-vm-ssh mis à jour')
}

import os
import testinfra.utils.ansible_runner
DOMAIN = os.environ.get("MOLECULE_DOMAIN", "nfss.test")
testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaclients")


def test_nfs_is_exported(host):
    with host.sudo():
        command = """exportfs | egrep -c '/var/nfs.*world'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_nfs_keytab_is_configured(host):
    # The role leaves no ambient Kerberos tickets behind (see
    # test_no_lingering_admin_credential_caches), so this query authenticates
    # itself: an nfs service ticket is minted from the host keytab into a
    # throwaway cache - the same scratch-cache pattern the role uses in
    # tasks/nfs-server.yml - and removed right after the query.
    service = f"nfs/datastore.{DOMAIN}"
    cache = "/tmp/testinfra-nfs-keytab-check.ccache"
    with host.sudo():
        command = (
            f"rm -f {cache}; "
            f"KRB5CCNAME={cache} kinit -k -t /etc/krb5.keytab {service} && "
            f"KRB5CCNAME={cache} ipa service-show {service}; "
            f"rc=$?; rm -f {cache}; exit $rc"
        )
        cmd = host.run(command)
    assert cmd.exit_status == 0
    assert "Keytab: True" in cmd.stdout


def test_nfs_server_is_running(host):
    with host.sudo():
        command = """service nfs-server status | grep -c 'active'"""
        cmd = host.run(command)
    assert int(cmd.stdout.rstrip()) >= 1


def test_exports_entry(host):
    with host.sudo():
        command = """grep '^/var/nfs' /etc/exports | grep -c 'rw'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout
    with host.sudo():
        command = """grep '^/var/nfs' /etc/exports | \
        grep -c 'sec=krb5:krb5i:krb5p'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_keytab_contains_nfs_principal(host):
    keytab = host.file("/etc/krb5.keytab")
    assert keytab.exists
    with host.sudo():
        command = f"""klist -kt /etc/krb5.keytab | \
        grep -c 'nfs/datastore.{DOMAIN}'"""
        cmd = host.run(command)
    assert int(cmd.stdout.rstrip()) >= 1


def test_mountpoint_mounted(host):
    # exact mountpoint match: a plain directory on the root fs must not count
    with host.sudo():
        command = """findmnt -n -o TARGET,FSTYPE --mountpoint /var/nfs"""
        cmd = host.run(command)
    line = cmd.stdout.strip()
    assert line, f"/var/nfs is not a mountpoint: {cmd.stderr}"
    assert 'xfs' in line, f"/var/nfs is mounted but not xfs: {line}"


def test_nfs_idmapd_is_running(host):
    with host.sudo():
        command = """service nfs-idmapd status | grep -c 'active'"""
        cmd = host.run(command)
    assert int(cmd.stdout.rstrip()) >= 1


def test_firewall_services(host):
    with host.sudo():
        command = """firewall-cmd --zone=internal \
        --list-services | grep -c nfs"""
        cmd = host.run(command)
    assert '1' in cmd.stdout
    with host.sudo():
        command = """firewall-cmd --zone=internal \
        --list-services | grep -c mountd"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_no_lingering_admin_credential_caches(host):
    # shuttled admin tickets (keytab fetch, automount reload) must be removed
    # once their consuming command ran; only the non-admin keytab validation
    # scratch cache may remain. datastore is both the nfs server and the only
    # ipaclient in this topology, so this host covers both call sites.
    with host.sudo():
        command = """find /tmp/nfs_server -maxdepth 1 \
        -name 'admin-*.ccache' 2>/dev/null | wc -l"""
        cmd = host.run(command)
    assert cmd.stdout.strip() == '0'


def test_no_lingering_keytab_fetch_artifacts(host):
    with host.sudo():
        command = """find /tmp/nfs_server -maxdepth 1 \\
        -name '*-keytab-fetch.ccache' -o -name '*-nfs.keytab.tmp' \\
        2>/dev/null | wc -l"""
        cmd = host.run(command)
    assert cmd.stdout.strip() == '0'

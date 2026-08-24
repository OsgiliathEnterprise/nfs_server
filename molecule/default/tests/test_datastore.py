testinfra_hosts = ["datastore.osgiliath.test"]


def test_nfs_is_exported(host):
    with host.sudo():
        command = """exportfs | egrep -c '/var/nfs.*world'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_nfs_keytab_is_configured(host):
    with host.sudo():
        command = """ipa service-show nfs/datastore.osgiliath.test | \
        grep -c 'Keytab: True'"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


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
        command = """klist -kt /etc/krb5.keytab | \
        grep -c 'nfs/datastore.osgiliath.test'"""
        cmd = host.run(command)
    assert int(cmd.stdout.rstrip()) >= 1


def test_mountpoint_mounted(host):
    with host.sudo():
        command = """df -T /var/nfs | grep -c xfs"""
        cmd = host.run(command)
    assert '1' in cmd.stdout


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

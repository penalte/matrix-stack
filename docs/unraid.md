# Unraid

Both images run in Unraid's standard Docker Manager from the templates in [`templates/`](../templates). They use the same settings as the [Compose files](../deploy). Read [Deployment](deployment.md) first for DNS, reverse proxies and the call tokens.

| Template | Runs | Default appdata |
|---|---|---|
| [`matrix-suite.xml`](../templates/matrix-suite.xml) | The homeserver | `/mnt/user/appdata/matrix-suite` |
| [`matrix-rtc.xml`](../templates/matrix-rtc.xml) | Calls, if they run on this server | `/mnt/user/appdata/matrix-rtc` |

## Add the templates

Copy each XML file to `/boot/config/plugins/dockerMan/templates-user/` as `my-<name>.xml`, for example `my-matrix-suite.xml`. Docker Manager names saved templates after their container, so the file you copy stays the one it updates.

## Install matrix-suite

1. In **Docker → Add Container**, select the `matrix-suite` template.
2. Set **Matrix server name**, **Public URL** and, for calls, **Call service URL**.
3. Map **Appdata** to a new folder on a local pool. If `8080` is taken, choose another **HTTP port** and use it in your reverse proxy.
4. Apply, then check the container log and wait for the health status to show `healthy`.
5. In Nginx Proxy Manager, forward the public hostname to the HTTP port with **Websockets Support** on, then set **Trusted proxy address** ([finding it](configuration.md#reverse-proxy-address)).

The first start creates `rtc-as` and `rtc-hs` in `appdata/matrix-suite/secrets/`. Copy them to the call host before you start matrix-rtc.

## Install matrix-rtc on Unraid

Skip this if calls run on a VPS. There, use the [Compose file](../deploy/matrix-rtc).

1. Copy the tokens into the new appdata folder:

   ```sh
   install -d -m 700 /mnt/user/appdata/matrix-rtc/secrets
   install -m 600 /mnt/user/appdata/matrix-suite/secrets/rtc-as /mnt/user/appdata/matrix-suite/secrets/rtc-hs \
     /mnt/user/appdata/matrix-rtc/secrets/
   ```

2. In **Docker → Add Container**, select the `matrix-rtc` template. Use the same **Matrix server name**, **Homeserver URL** and **Call service URL** as matrix-suite.
3. Keep the media ports at `30001/tcp` and `30002/udp`, and forward both from your router to Unraid.
4. In Nginx Proxy Manager, forward the call service hostname to the HTTP port, `8081` by default, with **Websockets Support** on.

To keep the two containers' traffic on the server, attach both to one custom Docker network and set the **internal URL** options as described in [Running both on one host](deployment.md#running-both-on-one-host).

## Notes

- **Single sign-on.** For Pocket ID, fill in **OIDC issuer**, **OIDC client ID** and **OIDC client secret** in **Advanced View**. [Sign-in](configuration.md#pocket-id-and-other-openid-connect-providers) gives the callback address to register with the provider.
- **Private folders.** `config/` and `branding/` in appdata are yours to edit over the share once matrix-suite has started. `secrets/`, `config-admin/`, `postgres/` and `synapse/` stay closed to the share on purpose: they hold keys and databases, and PostgreSQL refuses to start if its folder is opened up. Change them only as root, without recursive permission changes.
- **Branding.** Copy a `logo.svg` or `logo.png`, a `background.jpg` or a `welcome.html` to `appdata/matrix-suite/branding/` over the appdata share, then restart matrix-suite. Element Web uses them without further settings. [Customizing Element Web](configuration.md#customizing-element-web) lists the names and the other options.
- **WebUI.** The templates leave it empty. In **Advanced View**, set it to your public URL, such as `https://chat.example.org/`, for an Open WebUI link. Sign-in needs the HTTPS URL, not the plain HTTP port.
- **Icons.** Each template has its own icon from `templates/icons/`. A container added from an older template keeps the icon it was created with: in **Advanced View**, copy the template's **Icon URL** into the container, or re-add it from the updated template.
- **Restarts.** The templates set a 60-second stop timeout and the `unless-stopped` restart policy. If a service exhausts its retries, the container stops so Docker restarts it whole. Keep both if you customize the template.
- **User and group IDs.** `PUID=99` and `PGID=100` make the editable files in `appdata/<name>/config` belong to `nobody:users`. Services keep their own accounts, so leave privileged mode off and avoid recursive permission resets on appdata. [Unraid container settings](https://docs.unraid.net/unraid-os/using-unraid-to/run-docker-containers/managing-and-customizing-containers/)
- **Local builds.** To run an image built elsewhere, move it with `docker save` and `docker load`, and set the template's repository to its local tag, such as `matrix-suite:local`.
- **Community Applications.** Listing the templates in the catalog is a separate step. [Repository format](https://ca.unraid.net/submit/help/repository-xml) · [Submission portal](https://ca.unraid.net/submit)

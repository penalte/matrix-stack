# Unraid

Both images run in Unraid's standard Docker Manager from the templates in [`templates/`](../templates). They use the same settings as the [Compose files](../deploy). Read [Deployment](deployment.md) first for DNS, reverse proxies and the call tokens.

| Template | Runs | Default appdata |
|---|---|---|
| [`my-matrix-suite.xml`](../templates/my-matrix-suite.xml) | The homeserver | `/mnt/user/appdata/matrix-suite` |
| [`my-matrix-rtc.xml`](../templates/my-matrix-rtc.xml) | Calls, if they run on this server | `/mnt/user/appdata/matrix-rtc` |

## Add the templates

The templates already have the names Docker Manager gives a container's saved settings, `my-<name>.xml`. Copy them unchanged to `/boot/config/plugins/dockerMan/templates-user/`, or download them there in Unraid's terminal:

```sh
cd /boot/config/plugins/dockerMan/templates-user
wget https://raw.githubusercontent.com/penalte/matrix-stack/main/templates/my-matrix-suite.xml
# Only if calls run on this server:
wget https://raw.githubusercontent.com/penalte/matrix-stack/main/templates/my-matrix-rtc.xml
```

Do this once, before the first install. From then on the file holds the container's settings: change them with the container's **Edit**, and do not copy the template over it again, which would replace them.

Keep one template per container in that folder. **Edit** opens the first file whose `<Name>` matches the container, so a second copy under another file name, such as `matrix-suite.xml`, makes it show that copy's empty fields, and **Apply** then saves them over your settings. Delete such copies, or move them out of `templates-user`.

## Install matrix-suite

1. In **Docker → Add Container**, select the `matrix-suite` template.
2. Set **Matrix server name**, **Public URL** and, for calls, **Call service URL**.
3. Map **Appdata** to a new folder on a local pool. If `8080` is taken, choose another **HTTP port** and use it in your reverse proxy.
4. Apply, then check the container log and wait for the health status to show `healthy`.
5. In Nginx Proxy Manager, forward the public hostname to the HTTP port with **Websockets Support** on, then set **Trusted proxy address** ([finding it](configuration.md#reverse-proxy-address)).

The first start creates `rtc-as` and `rtc-hs` in `appdata/matrix-suite/secrets/`. Copy them to the call host before you start matrix-rtc.

### Fresh sign-in and provider logout

On 0.2.6 or later, open **Edit** and turn on **Advanced View**. For a shared browser, configure [your optional OIDC provider and MAS](configuration.md#fresh-sign-in-and-logout) first. Set **Fresh OIDC login** to `true` and **OIDC back-channel logout** to `logout_browser_only` if you want both policies.

If your saved template predates these settings, use **Add another Path, Port, Variable** and add two **Variable** entries with keys `MATRIX_OIDC_FORCE_REAUTH` and `MATRIX_OIDC_BACKCHANNEL_LOGOUT` and the values above. Click **Apply**, wait for matrix-suite to become healthy and [test sign-in](configuration.md#verify-the-session-policies).

### Choosing the web client

On 0.2.7 or later, choose **Web client** in **Edit** and click **Apply**. The default is `element`. To try `sable`, review the [switching instructions](configuration.md#web-client) first. On older saved templates add a Variable with key `MATRIX_WEB_CLIENT`.

With Sable selected, edit `/mnt/user/appdata/matrix-suite/config/sable.yaml`. New files include the [commented options](examples/sable.yaml). Uncomment only the settings you want and their parent keys. Restart matrix-suite and check `config-effective/sable.yaml`.

### Choosing the administration interface

In **Edit**, use **Administration interface**. Choose `ketesa` (default), `element` or `none` and click **Apply**. For an existing saved template without the dropdown, add a Variable with key `MATRIX_ADMIN_UI` in **Edit**.

With Ketesa selected, edit `/mnt/user/appdata/matrix-suite/config/ketesa.yaml` and restart matrix-suite. Adjust the path if you changed **Appdata**. The [commented example](examples/ketesa.yaml) lists the available settings. Check the merged result in `config-effective/ketesa.yaml`.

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

- **Single sign-on.** Local password sign-in works without an external provider. To add one, fill in **OIDC issuer**, **OIDC client ID** and **OIDC client secret** in **Advanced View**. [Sign-in](configuration.md#optional-openid-connect) gives the callback address to register with the provider. To change how sign-in works, such as hiding the password form, edit `appdata/matrix-suite/config/mas.yaml` as in [Changing how sign-in works](configuration.md#changing-how-sign-in-works), then restart.
- **Private folders.** `config/` and `branding/` in appdata are yours to edit over the share once matrix-suite has started. `secrets/`, `config-admin/`, `postgres/` and `synapse/` stay closed to the share on purpose: they hold keys and databases, and PostgreSQL refuses to start if its folder is opened up. Change them only as root, without recursive permission changes.
- **All settings.** Each file in `appdata/matrix-suite/config/` and `appdata/matrix-rtc/config/` has an example in [`docs/examples`](examples/) that lists every setting you can change in it, such as [`synapse.yaml`](examples/synapse.yaml), [`mas.yaml`](examples/mas.yaml) or [`element-web.yaml`](examples/element-web.yaml). Back up your file, then merge only the settings you want, including their parent keys. Replacing a file with a commented example removes existing overrides. Restart after editing.
- **Branding.** Copy a `logo.svg` or `logo.png`, a `background.jpg` or a `welcome.html` to `appdata/matrix-suite/branding/` over the appdata share, then restart matrix-suite. Element Web uses them without further settings. [Customizing Element Web](configuration.md#customizing-element-web) lists the names and the other options.
- **WebUI.** The templates leave it empty. In **Advanced View**, set it to your public URL, such as `https://chat.example.org/`, for an Open WebUI link. Sign-in needs the HTTPS URL, not the plain HTTP port.
- **Icons.** Each template has its own icon from `templates/icons/`. A container added from an older template keeps the icon it was created with: in **Edit**, switch to **Advanced View** and set **Icon URL** to the template's icon, such as `https://raw.githubusercontent.com/penalte/matrix-stack/main/templates/icons/matrix-suite.png`.
- **Restarts.** The templates set a 60-second stop timeout and the `unless-stopped` restart policy. If a service exhausts its retries, the container stops so Docker restarts it whole. Keep both if you customize the template.
- **User and group IDs.** `PUID=99` and `PGID=100` make the editable files in `appdata/<name>/config` belong to `nobody:users`. Services keep their own accounts, so leave privileged mode off and avoid recursive permission resets on appdata. [Unraid container settings](https://docs.unraid.net/unraid-os/using-unraid-to/run-docker-containers/managing-and-customizing-containers/)
- **Local builds.** To run an image built elsewhere, move it with `docker save` and `docker load`, and set the template's repository to its local tag, such as `matrix-suite:local`.
- **Community Applications.** Listing the templates in the catalog is a separate step. [Repository format](https://ca.unraid.net/submit/help/repository-xml) · [Submission portal](https://ca.unraid.net/submit)

## Optional settings in 0.5.0

See the [operator guide](0.5.0.md) for the new template variables. Keep your saved template. Add only the variables you want. If enabling a 120 second LiveKit drain, use `--stop-timeout=150` in Extra Parameters and check the timeout of any external stop script. `MATRIX_STOP_GRACE` is a Compose setting.

## Optional settings in 0.4.2

Saved templates retain their current settings. The new variables appear in Advanced View on new installs. Consult the [infrastructure guide](infrastructure.md) before adding them manually. Add /offsite as a private read-only Path for restic. Embedded TURN requires additional port mappings on the RTC host. Leave all new settings at their defaults during a normal upgrade.

## Monitoring and scheduling in 0.3.1

In Advanced View set Daily backup UTC and Scheduled backups to keep after adding a dedicated writable /backup Path. Set Prometheus metrics only on a trusted Docker network. No scrape port is published by the Unraid templates. For existing saved templates add the three optional [maintenance variables](configuration.md#monitoring-and-maintenance-on-both-images) manually. Run the [upgrade preflight](maintenance.md#check-an-upgrade) from a host terminal before applying the candidate.

## Management options in 0.3.0

Open Advanced View for QR login, Federation and Initial administrator. Saved templates can add the corresponding [variables](configuration.md) manually. Keep both selectors on inherit for existing overrides. Leave Initial administrator empty on upgrades. For backups, add a separate read/write Path mapped to /backup on each container. Use the container Console to run [matrixctl](operations.md) without the docker exec prefix.

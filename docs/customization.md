# Choosing settings for matrix-suite

For a family server, start with administrator-created accounts and invite-only rooms. Disable federation if everyone uses this server. For a small community, keep federation if members need to join other servers' rooms, control account creation in MAS and publish only selected rooms. **Decide separately who can get an account, who can join a room and which servers can communicate.**

This review covers the [image defaults](../images/matrix-suite/runtime/configure.py) and the versions pinned in the [Dockerfile](../images/matrix-suite/Dockerfile). Check your own `/data/config-effective/` for overrides. Upstream defaults that the image leaves implicit may be absent there.

| Component | Where to customize | What it controls |
|---|---|---|
| Synapse 1.167.1 | [synapse.yaml](examples/synapse.yaml) · 160 top-level keys in the example | Rooms, federation, directories, profiles, media, storage, notifications and resource limits |
| MAS 1.31.1-penalte.1 | [mas.yaml](examples/mas.yaml) | Accounts, password and OIDC sign-in, email, policies, sessions and OAuth clients |
| Element Web 1.12.38 | [element-web.yaml](examples/element-web.yaml) · 53 top-level keys | Web branding, preferences, 18 interface switches, calls and external services |
| Sable 26.12.5 | [sable.yaml](examples/sable.yaml) · 18 editable top-level keys | Sign-in, branding, links, calls, notifications and 268 preferences that can be suggested or locked |
| Ketesa 1.6.0 | [ketesa.yaml](examples/ketesa.yaml) | Default admin UI. Customize the name, logo, background, favicon, protected users, sidebar and visible features. |
| Element Admin 0.1.22 | [element-admin.yaml](examples/element-admin.yaml) | Discover the APIs from the server name or specify their URLs. Grant administrator rights in MAS. |

These counts describe the commented examples. They include options for other deployment modes, such as Synapse's native registration flow. Keep the generated database, identity, listener, signing key, MAS connection and RTC settings. Use the [environment variables](configuration.md#environment-variables) for deployment addresses, TURN and the first OIDC provider.

## Private family server

For a new local-only server, merge this into `/data/config/synapse.yaml`. The shipped image permits federation. Check for existing remote members and rooms before changing that.

```yaml
federation_domain_whitelist: []
require_auth_for_profile_requests: true
limit_profile_requests_to_users_who_share_rooms: true
allow_public_rooms_without_auth: false
allow_public_rooms_over_federation: false
allow_guest_access: false
encryption_enabled_by_default_for_room_type: invite
push:
  include_content: false
```

The two profile options must travel together when limiting lookups to shared rooms. This may make finding someone before the first invitation harder. The encryption default covers new local private and trusted private chat presets. Check existing rooms individually. Keep a recovery key for each account and test restoring encrypted history on a second device.

In `/data/config/element-web.yaml`, align the new-room form and remove the external integration manager if nobody uses it.

```yaml
default_federate: false
integrations_ui_url: null
integrations_rest_url: null
integrations_widgets_urls: null
setting_defaults:
  UIFeature.allowCreatingPublicRooms: false
  UIFeature.allowCreatingPublicSpaces: false
  UIFeature.registration: false
  RoomList.showMessagePreview: false
```

Room federation is fixed when the room is created. The interface switches apply only in this Element Web installation. Element X and other clients can make their own requests. Set invite-only join rules in each room and check its history visibility. A hidden directory entry alone leaves the join rule unchanged.

Use [local accounts](configuration.md#local-accounts) and leave OIDC unset for administrator-only provisioning. For a closed OIDC group, restrict assignment at the identity provider and test a user outside the group.

## Small community

Keep the existing federation behavior for a community that needs remote rooms. For a local community use the family federation settings. A nonempty `federation_domain_whitelist` restricts direct federation partners. Other servers can still participate in shared rooms through those partners.

| Decision | Suggested controls |
|---|---|
| Public lobby and private staff chat | Publish the lobby as an administrator. Keep staff rooms invite-only and encrypted. Use room power levels to delegate moderation. |
| Search and discovery | Keep `user_directory.search_all_users: false` for limited discovery. Review `allow_profile_lookup_over_federation` separately. Use `enable_room_list_search` for directory search, `room_list_publication_rules` for listings and `alias_creation_rules` for addresses. Rules are ordered, first match wins. |
| Onboarding | Link a Space or lobby in `/data/branding/home.html`. If trying `auto_join_rooms`, test a fresh MAS account before relying on it. Avoid automatically accepting arbitrary invitations. |
| Moderation and abuse | Start with `rc_invites`, `rc_room_creation`, `rc_reports` and `rc_joins` if measured abuse warrants changes. `block_non_admin_invites` also stops ordinary members inviting friends. Publish reporting instructions through Element's `report_event.admin_message_md`. |
| Announcements | Use Element's `user_notice` for a web-only banner. Use a read-only announcements room for mobile and web members. |

### Choose how new accounts are admitted

MAS handles registration. Changing Synapse's `enable_registration` can prevent startup. The following alternatives go in `/data/config/mas.yaml`.

**Password sign-up by token** needs working MAS email for this example. Issue registration tokens in the selected admin interface. Leave the registration interface visible for this flow.

```yaml
account:
  password_registration_enabled: true
  password_registration_token_required: true
  password_registration_email_required: true
```

**Single sign-on with a registration token** uses the [configured OIDC provider](configuration.md#optional-openid-connect). Its token requirement is independent of password registration. Keep the generated ID to merge into the existing provider. Allow the confirmation screen for new users.

```yaml
upstream_oauth2:
  providers:
    - id: 01KF5QNHKZBS6DVJN4WQMX68AG
      registration_token_required: true
      claims_imports:
        skip_confirmation: false
```

The generated provider normally creates accounts automatically from `preferred_username`, `name` and `email`. The default template lowercases `preferred_username` for new Matrix IDs. Check claim availability and username collisions after lowercasing. Test an administrator through OIDC in a separate browser before setting `passwords.enabled: false`. Keep a rollback copy. A provider entry alone cannot guarantee successful sign-in.

**Email and recovery** start with MAS mail discarded and password recovery off. Replace the sample host and addresses and [install the secret](configuration.md#secrets-in-overrides) at `/data/secrets/overrides/mas/smtp`. Merge any existing `account` keys into the same mapping.

```yaml
email:
  from: 'Community Chat <chat@example.org>'
  reply_to: 'Support <support@example.org>'
  transport: smtp
  mode: starttls
  hostname: smtp.example.org
  port: 587
  username: chat@example.org
  password: !secret smtp
account:
  password_recovery_enabled: true
```

Verify delivery and reset with a test account. Password reset and encrypted history recovery are separate operations. Synapse notification mail has its own `email` block and secret. For wider sign-up, review MAS `captcha`, `rate_limiting`, `passwords.minimum_complexity` and `policy.data` username and email rules. Keep experimental session expiry and session limits unchanged until tested on infrequently used phones.

## Branding and web preferences

Ketesa inherits the logo and background in `/data/branding/`. To give administration its own name and sidebar link, add the following to `config/ketesa.yaml`, replace the example address and restart matrix-suite.

```yaml
instance:
  name: Community administration
menu:
  - label: Open chat
    url: https://chat.example.org/
```

The [full example](examples/ketesa.yaml) includes translations, protected accounts and visibility settings. Hiding Federation or Registration tokens only changes the interface. Configure actual access in Synapse or MAS.

Use matching names on both sides. Set `brand` in Element Web and `branding.service_name` in MAS. Element's [logo, background and home page](configuration.md#customizing-element-web) belong under `/data/branding/`. MAS has its own `branding.policy_uri`, `tos_uri` and `imprint`. The built-in Element Admin configuration offers no theme controls.

For example, for a Portuguese community, merge this into `element-web.yaml` and replace the example name and origin.

```yaml
brand: Community Chat
default_theme: dark
default_country_code: PT
permalink_prefix: https://chat.example.org
setting_defaults:
  language: pt
  showTwelveHourTimestamps: false
  showJoinLeaves: false
  autoplayGifs: false
  autoplayVideo: false
```

The following preferences in [Element's settings registry](https://github.com/element-hq/element-web/blob/v1.12.38/apps/web/src/settings/Settings.tsx) support the configuration level. Keep dotted names as literal keys under `setting_defaults`. Existing account, device or room preferences can take precedence. Check complex values in the registry before setting them.

| Area | Preference names |
|---|---|
| Appearance | `language`, `theme`, `custom_themes`, `useCustomFontSize`, `layout`, `Images.size`, `RoomList.backgroundImage` |
| Clock and timeline | `showTwelveHourTimestamps`, `alwaysShowTimestamps`, `userTimezone`, `showRedactions`, `showJoinLeaves`, `showAvatarChanges`, `showDisplaynameChanges`, `useOnlyCurrentProfiles`, `scrollToBottomOnMessageSent` |
| Privacy and invites | `sendReadReceipts`, `showReadReceipts`, `sendTypingNotifications`, `showTypingNotifications`, `promptBeforeInviteUnknownUsers`, `RoomList.showMessagePreview`, `SpotlightSearch.showNsfwPublicRooms` |
| Media and calls | `mediaPreviewConfig`, `urlPreviewsEnabled`, `autoplayGifs`, `autoplayVideo`, `showChatEffects`, `enableWidgetScreenshots`, `lowBandwidth`, `VideoView.flipVideoHorizontally`, `enableLegacyCallsVoip`, `webRtcAllowPeerToPeer` |
| Composer | Prefix each with `MessageComposerInput.` — `suggestEmoji`, `showStickersButton`, `showPollsButton`, `insertTrailingColon`, `ctrlEnterToSend`, `surroundWith`, `autoReplaceEmoji`, `useMarkdown` |
| Text and navigation | `enableSyntaxHighlightLanguageDetection`, `expandCodeByDefault`, `showCodeLineNumbers`, `Pill.shouldShowPillAvatar`, `TextualBody.enableBigEmoji`, `ctrlFForSearch`, `autocompleteDelay` |
| Unread state | `Notifications.showbold`, `Notifications.activityIsUnread`, `Notifications.tac_only_notifications`, `readMarkerInViewThresholdMs`, `readMarkerOutOfViewThresholdMs` |
| Rooms and Spaces | `RoomList.showSections`, `RoomList.showPeopleSection`, `Spaces.allRoomsInHome`, `Spaces.enabledMetaSpaces`, `RoomList.CustomSectionData`, `RoomList.OrderedCustomSections` |
| Usually leave alone | `Registration.mobileRegistrationHelper`, `analyticsOptIn`, `developerMode`, `Performance.addSendMessageTimingMetadata`, `releaseAnnouncementData` |

See the [interface switches](examples/element-web.yaml) for hiding controls and [Labs](https://github.com/element-hq/element-web/blob/v1.12.38/docs/labs.md) for experimental flags under `features`. Keep Labs off for a stable shared installation. The public `/config.json` must never contain secrets.

## Calls, media and operating limits

| Goal | What to check |
|---|---|
| Keep Web and Element X calls working | Set `MATRIX_RTC_URL` and preserve discovery, app-service registration, `max_event_delay_duration`, `rc_message` and `rc_delayed_event_mgmt`. Test a DM and a group before choosing `element_call.use_exclusively`. Configure TURN on each image that needs it. |
| Run chat only | Omit `MATRIX_RTC_URL` and `MATRIX_RTC_INTERNAL_URL`. To hide web calling controls also set `setting_defaults` key `UIFeature.voip` to false. |
| Increase uploads | Set Synapse `max_upload_size`, the bundled nginx `client_max_body_size` in [nginx-extra.conf](configuration.md#native-overrides) and the external proxy limit. The bundled limit is 50m. Test an upload near the intended maximum. |
| Manage disk growth | Review `media_upload_limits`, `max_image_pixels` and `media_retention.remote_media_lifetime` first. Local media expiry can break old attachments. Message `retention` is separate. Back up before enabling deletion. |
| Control external requests | Review integrations, maps, Jitsi, identity servers, telemetry and bug reporting. Keep Synapse URL previews off unless you configure `url_preview_ip_range_blacklist` and verify private networks are excluded. Web settings alone cannot block server requests. |
| Tune a small host | Confirm [proxy trust](configuration.md#reverse-proxy-address) before changing per-IP limits. Measure memory, disk, active users and sync latency first. Change `caches`, presence or background update settings one at a time. |

## Apply and verify

1. Save a private copy of the affected override files. Merge only the selected keys under `/data/config/`. Lists replace generated lists except matching ID entries such as OIDC providers.
2. Restart matrix-suite. Check its health and logs, then inspect [effective previews](configuration.md#previews) locally. Reload Element and check `/config.json` with a fresh browser profile.
3. Test one permitted and one denied sign-up, admin access, room invitations, an encrypted message and a file transfer. Verify federation matches the chosen policy. For calls, test web to mobile over separate networks.
4. Restore the saved overrides and restart if a check fails. Restoring settings cannot undo deletions, account creation or a room's fixed federation choice.

### Version references

[Synapse configuration](https://github.com/element-hq/synapse/blob/v1.167.1/docs/usage/configuration/config_documentation.md) · [MAS schema](https://github.com/penalte/matrix-authentication-service/blob/1.31.1-penalte.1/docs/config.schema.json) · [Element Web configuration](https://github.com/element-hq/element-web/blob/v1.12.38/docs/config.md) · [Ketesa configuration](https://github.com/etkecc/ketesa/blob/v1.6.0/docs/config.md) · [Element Admin schema](https://github.com/element-hq/element-admin/blob/v0.1.22/src/config.ts)

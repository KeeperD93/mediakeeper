# The web app and its notifications

The portal installs like an app on Android, on an iPhone or an iPad, and on a computer. There is no store: it comes from the browser. It then opens from its own icon, and can send its notifications even when it is closed.

> [!IMPORTANT]
> Both need a **secure address** (`https://…`). Over plain `http://`, browsers neither install the portal as an app nor let it send notifications. The guides in [`docs/deployment/`](../deployment/README.md) put HTTPS in front of MediaKeeper.

## Install the app

### On Android

1. Open the portal in Chrome and sign in.
2. Tap your picture at the top, then **Install the app**.
3. Confirm in the window of the browser.

In Firefox, open the menu (the three dots) and choose **Add app to Home screen**.

### On an iPhone or an iPad

1. Open the portal in Safari.
2. Tap the **Share** button, then **Add to Home Screen**.
3. Open MediaKeeper from its new icon, and sign in.

Do not skip the last step: on an iPhone or an iPad, only the portal opened from its icon can receive notifications. This takes iOS or iPadOS 16.4 at least.

### On a computer

In Chrome or Edge, click your picture, then **Install the app**. In Safari on a Mac (version 17 or later), open the **File** menu, then **Add to Dock**. Firefox cannot install apps on a computer.

The guide shown at the first sign-in offers the app too, on its last page.

## Turn notifications on

They are turned on device by device:

1. On that device, open the portal, then **Settings → Notifications**.
2. Click **Turn notifications on**, and accept the question of the browser.
3. Click **Send a test**: it arrives on every device of the account that is turned on.

On the same page, each member picks what notifies them: a request that is available, a new episode, a news item, a poll, a movie coming out, a trophy… They can also set hours when nothing arrives (**Do not disturb**) or ask for **One summary a day**.

Signing out stops the notifications of that device. They start again when the same member signs back in there.

## For the administrator

**User portal → Configuration → Notifications** shows what the instance needs, and its state:

- **Sending**: the switch for the whole instance.
- **Contact address**: the services that carry the notifications ask for one. Left blank, the public address of `FRONTEND_ORIGIN` stands in. Without either, nothing is sent.
- **Chain state**: the signing keys, made when the first device is turned on, the contact, the number of devices and the last failure.

The server hands each notification, encrypted, to the service of the member's browser (Google, Mozilla, Apple or Microsoft): it needs access to the internet.

## When nothing arrives

| What the portal says | What to do |
| --- | --- |
| Notifications need a secure address (https) | Open the portal at its `https://` address, or put [HTTPS](../deployment/README.md) in front of it. |
| This browser does not offer notifications here | On an iPhone or an iPad, add the portal to the home screen, then open it from its icon. |
| Your browser blocks notifications for this site | Allow them in the settings of the browser for this address, then come back. |
| Your browser could not turn notifications on | Reload the page, then try again: the first time can take half a minute. If it goes on, an ad blocker, a VPN or a filtering DNS may keep the browser from its notification service. |
| Notifications are switched off on this server | Turn **Sending** on, and check the contact in **Chain state**. |
| No device could be reached | Turn notifications off then on again on the device, and read **Last failure**. |

On a [test instance](../deployment/README.md#a-second-instance-to-try-things-on), nothing leaves by itself: only what somebody does there reaches a phone.

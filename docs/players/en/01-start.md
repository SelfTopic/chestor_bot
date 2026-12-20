---
title: Getting started
help: start, beginner, newbie, commands, help
---
# 👋 Getting started

CheStor is a Tokyo Ghoul bot and a chat helper at the same time: a game, moderation, videos
and music from links. Almost every command is written **as plain text without a slash**,
exactly as in the subsection headings.

## First steps

1. Send the bot `/start` in a private chat: without it, the bot can't send you duel buttons
   and reminders.
2. Subscribe to the [@chestor_channel](https://t.me/chestor_channel) channel: the game won't
   open without a subscription.
3. **snap** for your first money.
4. **grow kagune** to become a ghoul.
5. **race profile** to see what you've become.

### /ache_voobche_delat

Send these commands one at a time, without a slash. Start with `snap`.

<details>
<summary>snap — earn your first CheSton</summary>

Send `snap` to earn **500–1,500 CheSton** every 10 minutes. After 100 snaps you unlock `drink coffee`.
</details>

<details>
<summary>grow kagune — become a ghoul</summary>

Send `grow kagune` to get a random kagune type. Then spend CheSton to increase its power by one every 10 minutes.
</details>

<details>
<summary>fight mob — earn experience</summary>

Send `fight mob` to face a random opponent. Win to earn experience and CheSton. A loss costs you health. You can fight again after 10 minutes.
</details>

<details>
<summary>train — improve your stats</summary>

Send `train` **in a private chat** with the bot. Pick a stat and check its price in CheSton. For example, increase strength to deal more damage.
</details>

<details>
<summary>race profile — check your progress</summary>

Send `race profile` to see your level, kagune power and stats. Check your health and hunger before a fight.
</details>

### /start

Meet the bot. Most importantly, it opens a private chat between you and the bot: Telegram
doesn't let bots write first. Without it you won't get duel choice buttons, hunger reminders
or your obituary.

### channel subscription

Only subscribers of [@chestor_channel](https://t.me/chestor_channel) can play as a ghoul (all
commands from "Ghoul and kagune", fights, coffee, snap and the rest). The channel has bot news,
events and giveaways. Without a subscription the bot shows two buttons instead of the game:
"Subscribe" and "I subscribed". Subscribe, press the second one and play. Everything else
(profile, music, videos, moderation) works without a subscription.

### tone (/tone)

Choose Polite or Rough. Rough is the default. In Polite mode the bot skips roasts.
Both modes use the same GIFs. Only admins can set the group tone.
Your private setting is independent of your language and group settings.

### language (/lang)

The language the bot speaks: buttons with languages. In a group only admins can change it, and
it's one for the whole chat. In a private chat everyone picks their own. Until you pick one, the
bot speaks your Telegram language, and in a new chat the language of whoever added it.

### profile (/profile)

Your card: name, race (human or ghoul), CheSton balance. The ghoul profile with stats is
**race profile**.

### nick, -nick (/nick)

Your nickname in a group: the bot calls you by it everywhere in that chat — replies, tops,
duels, RP and families. Each chat has its own, and in private the bot uses your Telegram name.

- `nick <text>` — set or change it, up to 32 characters, no `@` or links.
- `nick` — show the current one.
- `-nick` — remove it.

Moderation messages show the real name next to the nickname: "Admin (John)". A moderator
removes someone's nickname by replying `-nick` to their message. The nickname stays even if
you leave the chat and come back.

### /help

Describe your goal in your own words, for example `/help how do I restore health`.

Help right inside the bot.

- `/help` lists the sections with links to the docs channel.
- `/help <command>` shows one command or mechanic in detail: `/help snap`, `/help duel`,
  `/help coffee`, `/help hunger`.

It searches by command name, a part of it works too: `/help coffee` finds **drink coffee**.

Ask about combat in your own words. Try `/help how to fight` and choose **duel** or
**fight mob**. For a specific opponent, try `/help fight a friend` or `/help attack a mob`
to open the relevant topic directly.

Use `/help` to search. Simply replying to the bot does not open help.

### bot (chestor)

Just write **bot** and the bot answers.

## 🏆 Chat awards

### award

Anyone in a group can give another member a permanent award. Reply to their message
or put their @username or Telegram ID before the title.

```
award @username 🎰 High roller
For the boldest bet of the evening
```

The first emoji becomes the badge. Skip it to use 🥇. The title can have up to 32
characters. Add an optional description of up to 256 characters on the next line.
You can give one award every 30 seconds per chat. You cannot award yourself or a bot.

### my awards, awards

**My awards** shows your awards in this chat. Reply with **awards** or type
**awards @username** to see a member's awards. Tap a title to see the description,
author and date. The newest awards come first, ten per page. Your profile shows
the count in this group. Awards stay with you if you leave and rejoin.

### remove award, clear awards

**Remove award 2** removes your award #2. The number before the badge stays the same
when the list changes. **Clear awards** asks for confirmation before removing all of them.

Admins can remove someone else's awards by replying to the recipient or typing
**remove award 2 @username** or **clear awards @username**. Giving an award does not
grant permission to revoke it.

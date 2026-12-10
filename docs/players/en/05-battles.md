---
title: Fights and duels
help: fight, fights, battle, mob, mobs
---
# ⚔️ Fights and duels

### fight mob

Start a fight with a random mob using **"fight mob"**. You can fight again in **10 minutes**.

- The bot shows the mob's intent before each round.
- Choose one action per round. Buttons show its hunger cost, which depends on your kagune.
- If you don't choose within **30 seconds**, the bot chooses Concentrate for you.
- A fight lasts up to **12 rounds**. A fighter whose health reaches zero loses. If the fight
  lasts 12 rounds or both fighters are knocked out at once, it is a draw.
- **Win:** CheSton (amount depends on your level), XP (5 times less than for a duel), and a
  15% chance of 1–2 RC cells. HP is saved after a fight; a knocked-out fighter is left at 1 HP.
- The bot counts mob fights: total, wins, and losses.

### actions in a fight

| Action | What it does |
|:--|:--|
| Quick strike | A low-cost attack; effective against a crushing blow, but stopped by a parry. |
| Parry | Stops a quick strike and damages the opponent's posture; a crushing blow breaks through it. |
| Crushing blow | Deals heavy pressure to health and posture, but a quick strike interrupts it. |
| Concentrate | Restores hunger and posture. Attacks hurt more while you're concentrating. |

Attacks cost hunger. At **15% hunger or less**, you can't parry and incoming damage is higher.
Broken posture makes you take more damage; below 15% health, speed and dexterity decrease.
Regeneration may trigger at the end of a round if you have enough hunger and your posture
isn't broken.

### duel

Challenge another player by **replying to their message**, or use **"duel @username"** or
**"duel <id>"**.

1. **Both players confirm with buttons** within one minute. If either player doesn't confirm,
   the duel is cancelled.
2. Both players choose actions simultaneously in private messages with the bot. Each round
   lasts 30 seconds; a missed move becomes Concentrate. The old "for real / give a handicap"
   choice is gone.
3. The fight ends by knockout or after 12 rounds. A draw is possible. Remaining health and
   hunger are saved after the fight; a knocked-out loser is left at 1 HP.
4. If there is a winner, they have one minute to choose the loser's fate:

| Choice | What happens |
|:--|:--|
| 💰 Rob | Take 10–25% of their CheSton; for a family member, money comes from the shared family account. |
| 🍖 Eat | Kill the loser's ghoul, gain RC cells, and restore hunger. |
| 🕊️ Let go | Take nothing. |

No choice within a minute means the loser is released. The winner gets XP either way.

**A duel won't start if:**

- one player has no living ghoul or has less than 5 HP;
- someone is already in another fight;
- either player has never messaged the bot privately — invitations and moves are sent there;
- the limit is reached: 20 duels per player a day, or 5 with the same opponent;
- you challenge yourself or your spouse.

Mob fights don't count toward the duel limit.

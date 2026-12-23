# Proposal

## Why

The only user guide was the README: 6,600 words in long paragraphs, one per feature, written as the features came. A person who does not know AWS or a terminal cannot find their way in it, there is no picture, and the everyday steps are mixed with bucket paths and command options.

Every feature was compared with the README, `docs/aws-access.md` and the specs, on the pages (with made-up files and a simulated AWS) and in the terminal help. What the old text had wrong or did not say:

- "About $1 per TB per month" is true in three of the six regions with known prices; it is about $2 in Frankfurt, Singapore and Sydney.
- It did not say that AWS closes a free plan account after 6 months at most, and deletes its content 90 days later. An archive in such an account would be lost.
- It did not say how to update IceDepot, how to start again on a new computer, or what real archives and restores cost.
- Installing needed Git and a clone. One uv command installs the latest code without them.

## What Changes

- A new user guide in `docs/guide/`: seven pages for everyone (get started, archive, look through, get back, look after, Apple Photos, questions), in plain words with pictures, and two pages for technical users (commands, how it works behind).
- Technical details inside the pages for everyone are in closed parts marked "For technical users".
- The README becomes a short front page: what IceDepot is, status, install, the way to the guide, limitations, privacy, disclaimer. The text the app points to, Limitations, stays there.
- `docs/README.md` and `docs/aws-access.md` link to the guide.

## Not in this change

- No change to the app. The setup page does not warn about the free plan of AWS yet; only the guide does.

## Impact

- Documentation and pictures only. The pictures show generated files, a made-up user and the fake account `123456789012`.

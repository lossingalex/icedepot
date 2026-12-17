## 1. Setup stack

- [x] 1.1 Rewrite the inline restore function: ready markers, top-level basket listing, basket files read once, `.sent` only if absent, one summary
- [x] 1.2 Remove the function role's access to `data/`
- [x] 1.3 Tests against moto: whole basket, duplicate and simultaneous events, file in no basket, markers written by the app, file in two baskets, keys with spaces and accents, more than 1,000 files, never reads `data/`, sent basket skipped, summary text, inline code size

## 2. App

- [ ] 2.1 `restore.ready_marker_key(basket_id, key)`, the same rule as the function (a test checks both agree)
- [ ] 2.2 `request` writes the markers of files answered as already restored or not archived; a failed write is logged and the request goes on
- [ ] 2.3 Tests with moto

## 3. Docs

- [x] 3.1 `docs/aws-access.md`: how the email works, the subscription confirmation step, the rights and the cost
- [x] 3.2 `docs/SPEC.md` 5.3 and 6
- [ ] 3.3 README and CHANGELOG: stack update needed, confirm the subscription

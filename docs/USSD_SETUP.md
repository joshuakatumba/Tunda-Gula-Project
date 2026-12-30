# USSD setup (basic phones)

The code is ready but switched off. This page lists what to do to get a USSD code,
so the paperwork can start early. Approval by the networks takes weeks, so start now.

## What is built

- Callback: `POST /api/v1/market/ussd/` (file `backend/market_data/ussd.py`), in the
  Africa's Talking format: it receives `sessionId`, `serviceCode`, `phoneNumber`, `text`
  and answers `CON …` (more to come) or `END …` (session closed).
- Menu:
  - `1` Market prices: choose region, then crop, see the price.
  - `2` My orders and payments: the last 3 orders of the account with this phone number.
  - `3` Price SMS: `1` start (choose region, then crop), `2` stop all.
- Price SMS for people who subscribed go out with the daily job
  `python manage.py send_daily_price_alerts` (SMS still goes through Twilio, `notifications/sms.py`).
- Subscriptions and field reports can be seen in the Django admin (Market data).

## Steps to get a code (through Africa's Talking)

1. **Open an Africa's Talking account** at africastalking.com and test in the free sandbox
   first (it has a USSD simulator; no paperwork needed).
2. **Company documents for going live** (have these ready as PDF):
   certificate of incorporation, TIN certificate, trading licence, the director's national ID,
   and a short letter on company letterhead describing the service and the menu above.
3. **Choose the type of code**:
   - *Shared code* (a channel under Africa's Talking's own code, like `*384*NNN#`):
     cheaper and faster. Good for the start.
   - *Dedicated code* (our own, like `*NNN#`): needs approval by the Uganda Communications
     Commission (UCC) and by each network. Slower and costs more.
4. **Ask Africa's Talking for current prices and timelines** for Uganda: setup fee, monthly fee,
   and the per-session cost. Ask who pays per session (us or the user). Users should not pay.
5. **Networks**: ask for the code on **MTN Uganda and Airtel Uganda**. Each network approves
   separately; Africa's Talking submits the request for us.
6. **Content approval**: send the menu text (above) when asked. Keep it in plain English first;
   Luganda can follow once a native speaker checks it.
7. **Set the callback URL** in the Africa's Talking dashboard (USSD → your channel):
   `https://<our-domain>/api/v1/market/ussd/?key=<USSD_CALLBACK_KEY>`

## Switching it on

Set these in the server's environment and restart the backend:

```
USSD_ENABLED=true
USSD_CALLBACK_KEY=<a long random string, the same as in the callback URL>
```

With `USSD_ENABLED` unset or false, the URL answers 404 and no subscriber SMS is sent.

## Before going live

- Try every menu path in the Africa's Talking simulator.
- Make sure each screen stays under 182 characters (the handler cuts the orders screen).
- Africa's Talking does not sign USSD callbacks, so keep `USSD_CALLBACK_KEY` set and secret.
- Load the reference prices (`fetch_market_prices`) so the crop list is not empty.

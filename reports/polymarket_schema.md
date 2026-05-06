# Polymarket Gamma — schema probe

- Probed at: `2026-05-06T16:17:54.840684+00:00`
- Endpoint: `https://gamma-api.polymarket.com/markets`
- Total active markets sampled (deduped): **700**
- BTC-like (mentions bitcoin/btc + up/down/5m): **19**

## Top-level keys observed across all sampled markets

| Key | Present in N records |
|---|---|
| `id` | 700 |
| `question` | 700 |
| `conditionId` | 700 |
| `slug` | 700 |
| `endDate` | 700 |
| `liquidity` | 700 |
| `startDate` | 700 |
| `description` | 700 |
| `outcomes` | 700 |
| `active` | 700 |
| `closed` | 700 |
| `marketMakerAddress` | 700 |
| `createdAt` | 700 |
| `updatedAt` | 700 |
| `new` | 700 |
| `featured` | 700 |
| `archived` | 700 |
| `restricted` | 700 |
| `questionID` | 700 |
| `enableOrderBook` | 700 |
| `orderPriceMinTickSize` | 700 |
| `orderMinSize` | 700 |
| `liquidityNum` | 700 |
| `endDateIso` | 700 |
| `hasReviewedDates` | 700 |
| `clobTokenIds` | 700 |
| `liquidityClob` | 700 |
| `acceptingOrders` | 700 |
| `negRisk` | 700 |
| `events` | 700 |
| `ready` | 700 |
| `funded` | 700 |
| `acceptingOrdersTimestamp` | 700 |
| `cyom` | 700 |
| `competitive` | 700 |
| `pagerDutyNotificationEnabled` | 700 |
| `approved` | 700 |
| `rewardsMinSize` | 700 |
| `rewardsMaxSpread` | 700 |
| `spread` | 700 |
| `bestAsk` | 700 |
| `automaticallyActive` | 700 |
| `clearBookOnStart` | 700 |
| `manualActivation` | 700 |
| `negRiskOther` | 700 |
| `umaResolutionStatuses` | 700 |
| `pendingDeployment` | 700 |
| `deploying` | 700 |
| `rfqEnabled` | 700 |
| `holdingRewardsEnabled` | 700 |
| `feesEnabled` | 700 |
| `requiresTranslation` | 700 |
| `feeType` | 700 |
| `makerBaseFee` | 699 |
| `takerBaseFee` | 699 |
| `bestBid` | 699 |
| `feeSchedule` | 699 |
| `outcomePrices` | 692 |
| `startDateIso` | 692 |
| `image` | 682 |
| `icon` | 682 |
| `submitted_by` | 577 |
| `resolvedBy` | 577 |
| `umaBond` | 577 |
| `umaReward` | 577 |
| `negRiskRequestID` | 577 |
| `deployingTimestamp` | 577 |
| `groupItemThreshold` | 565 |
| `resolutionSource` | 557 |
| `customLiveness` | 554 |
| `groupItemTitle` | 506 |
| `showGmpSeries` | 337 |
| `showGmpOutcome` | 337 |
| `negRiskMarketID` | 308 |
| `gameStartTime` | 238 |
| `secondsDelay` | 238 |
| `sportsMarketType` | 238 |
| `volume` | 233 |
| `volumeNum` | 233 |
| `volumeClob` | 233 |
| `volume24hr` | 232 |
| `volume1wk` | 232 |
| `volume1mo` | 232 |
| `volume1yr` | 232 |
| `volume24hrClob` | 232 |
| `volume1wkClob` | 232 |
| `volume1moClob` | 232 |
| `volume1yrClob` | 232 |
| `eventStartTime` | 232 |
| `lastTradePrice` | 220 |
| `seriesColor` | 197 |
| `oneMonthPriceChange` | 154 |
| `makerRebatesFeeShareBps` | 123 |
| `oneWeekPriceChange` | 99 |
| `oneDayPriceChange` | 61 |
| `oneHourPriceChange` | 23 |
| `oneYearPriceChange` | 16 |
| `gameId` | 15 |
| `line` | 14 |
| `volume24hrAmm` | 8 |
| `volume1wkAmm` | 8 |
| `volume1moAmm` | 8 |
| `volume1yrAmm` | 8 |
| `volumeAmm` | 8 |
| `liquidityAmm` | 8 |
| `clobRewards` | 7 |

## BTC-like sample (first record, redacted)

```json
{
  "id": "2175765",
  "question": "Bitcoin Up or Down - May 7, 12:05PM-12:10PM ET",
  "conditionId": "0x893cee0b90cc04bc84832b20a844804a8118145416e39c52cf0dfdf2dbc84a3d",
  "slug": "btc-updown-5m-1778169900",
  "resolutionSource": "https://data.chain.link/streams/btc-usd",
  "endDate": "2026-05-07T16:10:00Z",
  "liquidity": "0",
  "startDate": "2026-05-06T16:12:41.159311Z",
  "image": "https://polymarket-upload.s3.us-east-2.amazonaws.com/BTC+fullsize.png",
  "icon": "https://polymarket-upload.s3.us-east-2.amazonaws.com/BTC+fullsize.png",
  "description": "This market will resolve to \"Up\" if the Bitcoin price at the end of the time range specified in the title is greater than or equal to the price at the beginning of that range. Otherwise, it will resolve to \"Down\".\nThe resolution source for this market is information from Chainlink, specifically the BTC/USD data stream available at https://data.chain.link/streams/btc-usd.\nPlease note that this market is about the price according to Chainlink data stream BTC/USD, not according to other sources or spot markets.",
  "outcomes": "[\"Up\", \"Down\"]",
  "volume": "0",
  "active": true,
  "closed": false,
  "marketMakerAddress": "",
  "createdAt": "2026-05-06T16:11:41.500393Z",
  "updatedAt": "2026-05-06T16:12:41.442567Z",
  "new": false,
  "featured": false,
  "archived": false,
  "restricted": true,
  "groupItemThreshold": "0",
  "questionID": "0x6e35e129e9a3330aa5508c3b92d13266e916dd8fb8fd713f864e487430074e09",
  "enableOrderBook": true,
  "orderPriceMinTickSize": 0.01,
  "orderMinSize": 5,
  "volumeNum": 0,
  "liquidityNum": 0,
  "endDateIso": "2026-05-07",
  "hasReviewedDates": true,
  "volume24hr": 0,
  "volume1wk": 0,
  "volume1mo": 0,
  "volume1yr": 0,
  "clobTokenIds": "[\"32780278213569404685402762959557645564236533545613975605493479946428142451037\", \"113575648786075483858942849826206093279458242760570118923850449500248884429783\"]",
  "volume24hrAmm": 0,
  "volume1wkAmm": 0,
  "volume1moAmm": 0,
  "volume1yrAmm": 0,
  "volume24hrClob": 0,
  "volume1wkClob": 0,
  "volume1moClob": 0,
  "volume1yrClob": 0,
  "volumeAmm": 0,
  "volumeClob": 0,
  "liquidityAmm": 0,
  "liquidityClob": 0,
  "makerBaseFee": 1000,
  "takerBaseFee": 1000,
  "acceptingOrders": true,
  "negRisk": false,
  "events": [
    {
      "id": "455683",
      "ticker": "btc-updown-5m-1778169900",
      "slug": "btc-updown-5m-1778169900",
      "title": "Bitcoin Up or Down - May 7, 12:05PM-12:10PM ET",
      "description": "This m
```

## Active sample (first record, full payload)

```json
{
  "id": "540816",
  "question": "Russia-Ukraine Ceasefire before GTA VI?",
  "conditionId": "0x9c1a953fe92c8357f1b646ba25d983aa83e90c525992db14fb726fa895cb5763",
  "slug": "russia-ukraine-ceasefire-before-gta-vi-554",
  "resolutionSource": "",
  "endDate": "2026-07-31T12:00:00Z",
  "liquidity": "51209.1863",
  "startDate": "2025-05-02T15:48:00.174Z",
  "image": "https://polymarket-upload.s3.us-east-2.amazonaws.com/what-will-happen-before-gta-vi-7hpNkEzQEqUE.jpg",
  "icon": "https://polymarket-upload.s3.us-east-2.amazonaws.com/what-will-happen-before-gta-vi-7hpNkEzQEqUE.jpg",
  "description": "This market will resolve to \"Yes\" if  if there is an official ceasefire agreement, defined as a publicly announced and mutually agreed halt in military engagement, between Russia and Ukraine before Grand Theft Auto VI is officially released in the US. Otherwise, this market will resolve to \"No\".\n\nIf neither occurs by July 31, 2026, 11:59 PM ET, this market will resolve to 50-50.\n\nFor the purposes of this market, \"release\" refers to the game becoming publicly available for purchase or download in the US. Early access, beta versions, other forms of pre-release availability, or leaks will not count as an official release. If the release is only for certain consoles (e.g. Xbox Series X/S) it will count.\n\nThe resolution source for the release of GTA VI is official information from Rockstar Games or its parent company, Take-Two Interactive.\n\nOnly ceasefires which constitute a general pause in the conflict will qualify. Ceasefires which only apply to energy infrastructure, the Black Sea, or other similar agreements will not qualify.\n\nAny form of informal agreement will not be considered an official ceasefire. Humanitarian pauses will not count toward the resolution of this market.\n\nThe resolution for a ceasefire will be based on official announcements from both Russia and Ukraine; however, a wide consensus of credible media reporting stating an official ceasefire agreement between Russia and Ukraine has been reached will suffice.\n",
  "outcomes": "[\"Yes\", \"No\"]",
  "outcomePrices": "[\"0.555\", \"0.445\"]",
  "volume": "1657481.479399047",
  "active": true,
  "closed": false,
  "marketMakerAddress": "",
  "createdAt": "2025-05-02T15:03:10.397014Z",
  "updatedAt": "2026-05-06T16:13:55.795089Z",
  "new": false,
  "featured": false,
  "submitted_by": "0x91430CaD2d3975766499717fA0D66A78D814E5c5",
  "archived": false,
  "resolvedBy": "0x6A9D222616C90FcA57
```
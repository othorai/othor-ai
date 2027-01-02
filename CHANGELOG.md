# Changelog

Notable changes for people running Othor AI, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions are the product's own
(the same number as the images and `/healthz`).

## [Unreleased]

## [0.61.21] - 2027-01-02

### Changed
- A money range is written in the unit its figures need: "₹4.8–5.2 L" or "$48–52K", where it read "₹0.0–0.1 Cr" or "$0.0–0.1M". Runs already made replay as they were ([#350](https://github.com/othorai/othor-ai/issues/350)).
- A forecast chart's months are evenly spaced, so a year no longer reads "Dec Jan Feb Apr Jun" ([#243](https://github.com/othorai/othor-ai/issues/243)).

### Fixed
- A short Google Sheets outage no longer fails the night or disconnects the sheet. Othor AI asks Google up to three times; if it still can't answer, the sheet is marked as not read that night and the rest of the run goes on.
- Forecasts: a long known pattern, such as a customer’s two-month pause, no longer leaves every weekly number without a forecast, and the page no longer says "needs 1 more week of history" week after week.
- A brief whose lead has been open for weeks says when its words are about the latest one: "Still open, day 33. Latest: …", where it read as if that one week had been open 33 days.
- The email to the install's operator that a night failed goes out only once no other try is waiting.
- Home’s top card: the dots run evenly across the whole card with no dark boxes behind the words, the chart sits on the same dots as its background, a steep line has no holes, and a usual range is one even area.
- A range from a negative to a positive number keeps both ends: "−3% to 3%", where it could read "−3%" ([#351](https://github.com/othorai/othor-ai/issues/351)).
- Self-hosted: a second install on one machine gets its own storage, and the installer says so when it finds another install's database. An install made before this keeps its name and its data ([#239](https://github.com/othorai/othor-ai/issues/239)).
- The check on AI-written sentences reads "₹2 Crore" and "5 Million" as it reads "₹2 crore", so a figure in the wrong scale is caught however it is written ([#347](https://github.com/othorai/othor-ai/issues/347)).
- The daily clean-up clears the saved input of an AI call that was refused or had no answer once it is over 90 days old, however old it is. One the clean-up had missed for more than a week was kept ([#349](https://github.com/othorai/othor-ai/issues/349)).
- Columns that hold login keys (API keys, access and refresh tokens, client secrets, private keys) are left out like personal columns: never read, stored or shown. Columns an earlier scan kept are marked when you update.
- Enterprise Edition: a member who covers every area, or "Other numbers", gets forecasts of their part ([#479](https://github.com/othorai/othor-ai/issues/479)).
- othor.ai only: a trial email to a name with no letters starts "Hi,".
- othor.ai only: a pricing page with six example companies and their whole bill, and eleven new blog posts, each shown from its date.

### Thanks

- [@flaviomartil](https://github.com/flaviomartil) for the separate installs and the even months (#239, #243), [@koustavx08](https://github.com/koustavx08) for the money ranges, the scale words and the clean-up, and for reporting all four of #347, #349, #350 and #351, and [@joyantaghosh](https://github.com/joyantaghosh) for the ranges across zero (#351).

## [0.61.20] - 2026-12-31

### Changed
- Home: the band behind the top finding draws that finding's own chart in dots, from the numbers stored with it, in place of the blue picture. It draws once and then stays still.
- The side menu is plain white.
- othor.ai only: the home page, the sign-up steps and the tops of the other pages have a new look drawn in dots, and there are 14 new blog posts, each shown from its date.

### Fixed
- othor.ai only: pressing play on the home page's video no longer moves the headline and the points above it.

## [0.61.19] - 2026-12-31

Everyone running their own copy should update, above all a company with members (Enterprise Edition).

### Security
- Members (Enterprise Edition): more checks that a member sees only the part of the business they were given, in answers and in briefs.
- Sources that connect through an API, and ClickHouse, no longer use the orjson library, which has open flaws and no fixed release yet.

### Fixed
- A number in days under 10 keeps one decimal, so a finding no longer reads "4 d against the 4 d expected". It now reads "4.5 d against the 4 d expected (likely range 3.8–4.1 d)". Runs already made replay as they were.
- A brief's quiet update no longer says a number is "back to its usual level" when its tile says it is outside its usual range.
- A goal has one state everywhere. Home, Forecasts, the briefs and the suggestions now all say "off track" or all say "at risk".
- After an update marked a column as personal, one number that read it could stop every nightly run and every brief. Now only what reads the column stops: the number, or just its breakdown when only that reads it. The Business Model page and Sweep say why, the rest of the night runs, and the column is still never read. A new number on a personal column is still refused ([#425](https://github.com/othorai/othor-ai/issues/425)).
- When a nightly run failed, the email that tells the owner was never sent. It now goes out once, after the last try fails ([#426](https://github.com/othorai/othor-ai/issues/426)).

### Thanks

- Aranya ([@half-Blood-Prince-2005](https://github.com/half-Blood-Prince-2005)) reported both, with clear steps to see them (#425, #426).

## [0.61.18] - 2026-12-29

### Fixed
- Google Sheets: an amount in a merged cell was read once for every row the merge covers, so a sum could be too high. It now counts once, on its first row. Merged names and dates still fill down ([#398](https://github.com/othorai/othor-ai/issues/398)).
- When the copy of a Google Sheet or a file can't be read, for example after a column was renamed, the reason is now said in plain words instead of an error page ([#378](https://github.com/othorai/othor-ai/issues/378)).
- With both a sales number and a cost of sales, and neither marked as a headline number, the cost could be read as the company's revenue: its gross margin showed 0% and its size could be wrong. A cost is no longer read as revenue ([#406](https://github.com/othorai/othor-ai/issues/406)).

### Changed
- A step change in a number measured in days or hours is shown with money at risk only when it moved by at least half a day, or half an hour. A change of a few hours on a very small number could be sized at half of the money linked to it. Runs already made replay as they were.
- When the spread of a number widens in a step (dispatch times less predictable at one plant), the money at risk is the extra spread as a share of the usual level, the same way as the check for less predictable numbers. A doubled spread used to count half of the money linked to it.
- othor.ai only: the home page's first fold reads "Head of Intelligence for Visionary Leaders" over a painting made with AI, one of three picked at random each time, with the repository's star count beside "Free & Open source". The test of two photos is over and its counting is removed.

### Thanks

- Joyanta Ghosh ([@joyantaghosh](https://github.com/joyantaghosh), #402) and [@ronitgupta138](https://github.com/ronitgupta138) (#403): the first two fixes above. Joyanta Ghosh also reported #406.

## [0.61.17] - 2026-12-28

Everyone running their own copy should update. Pages open while you update ask for one reload.

### Security
- A session ends 90 days after its sign-in, however often it is used, and still after 30 days without use. Anyone signed in for longer signs in again. Resetting a person's two-step sign-in now signs them out of the company.
- Uploads: one request can send up to 2 MB, and the pages that take files allow more for people who are signed in (100 MB at once in setup, each file up to 25 MB). A company keeps up to 300 uploaded files, 2 GB in all, and can add as much in a day.
- PostgreSQL: Test connection looks further into what a login could do before accepting it. A login that could change data may now be refused, with the reason in plain words. A source that is already connected keeps running.
- What reaches a model is checked for personal column names on every call, earlier messages in a conversation included, and email addresses and phone numbers in text are masked first (PDFs and images are sent as they are). A member's chat gives the model only the names of numbers they can see.
- The number check on a model's words also covers figures said without a number, such as "doubled" or "by a third".
- One-time codes and links, forms and queries are checked more strictly.

### Fixed
- With the private-address check on (`OTHOR_SOURCE_HOST_GUARD`), two first connections to MySQL, SQL Server or Oracle at the same moment could break every address look-up until a restart. The check is now put in place once ([#400](https://github.com/othorai/othor-ai/issues/400)).

### Changed
- The README says more exactly what the read-only check covers: it refuses the write and admin rights it looks for, and is no replacement for giving Othor AI a login that can only read.

### Thanks

- Kalpajit Bepary ([@Kalpajit0406](https://github.com/Kalpajit0406)): the private report behind this release.
- [@borude-555](https://github.com/borude-555): finding #400.

## [0.61.16] - 2026-12-27

### Fixed
- With more than 50 customers, net revenue by customer was wrong for some of the customers it named, and some showed as negative. Numbers worked out from other numbers now use every customer's own figures, and only then keep the largest 50 and put the rest in "Other". The same goes for any other breakdown with more names than its limit. The company total and the totals by region were right. The next night's run has the corrected figures; earlier runs stay as they were made ([#307](https://github.com/othorai/othor-ai/issues/307)).

### Thanks

- [@christdh213-droid](https://github.com/christdh213-droid) (#384): finding #307 and writing the fix.

## [0.61.15] - 2026-12-27

Everyone running their own copy should update.

### Security
- Personal columns under names the rules missed are now left out, like the others: contact numbers, cell phones, emergency contacts, PAN and Aadhaar card numbers, dates of birth named "birthdate", monthly or yearly salary and net pay, contact persons, IBANs, passport numbers, driving licences and voter IDs, payment card numbers, and passwords. Updating also flags the ones earlier scans kept and clears what was stored about them. A number built on one of these columns has to be changed to another column.

### Thanks

- Kalpajit Bepary ([@Kalpajit0406](https://github.com/Kalpajit0406)): the private report of the names we missed.
- ALAN S: the private report on what a member could open in a finding, fixed in 0.61.12.

## [0.61.14] - 2026-12-27

Everyone running their own copy should update, above all if your company has members or reads Oracle, SQL Server, Snowflake, Redshift or ClickHouse. A login that can change data may now be refused: give Othor AI one that can only read.

### Security
- Members: a person given single numbers only, with no area, sees those numbers and nothing else. A brief that shows a shared number is closed to a person whose switch for shared numbers is off, and a goal drafted for a member reads only their part's goals.
- A company's export no longer holds anyone's two-step sign-in details.
- The check that a login can only read now refuses a right to change some columns (Oracle, SQL Server), a right given through a database role (Snowflake), a system right given to the login itself (Redshift), and any ClickHouse grant it can't read (#337).
- With the check on private addresses switched on, every address MySQL, SQL Server and Oracle look up while connecting is checked, a redirect by the server included.
- Personal columns are kept for each schema and table, so two tables with the same name in different schemas are never mixed up.
- The night no longer reads a table you set aside as Ignored or Excluded, not even to count its rows.
- Google Sheets file ids and "back to" addresses are checked more strictly.

### Changed
- The sign-in code email says the code works only in the browser where you asked for it.
- Data Spy traces every open finding at night, so the first answer about one in the side panel comes sooner.

### Fixed
- Google Sheets: a customer whose name starts with "Total" is no longer taken for a total row and left out (#294, #300).
- Two processes starting together on a new install no longer stop with an error over the key file (#332).

### Thanks

- [@borude-555](https://github.com/borude-555) (#337): the fix above.
- Rupam Ghosh ([@rupamghosh2006](https://github.com/rupamghosh2006)) and Mohamad Shafeez ([@mohamad-shafeez](https://github.com/mohamad-shafeez)): the private security reports.
- [@subhodip012345-jpg](https://github.com/subhodip012345-jpg) and [@debojitsaha](https://github.com/debojitsaha): finding and reproducing #332.

## [0.61.13] - 2026-12-26

Everyone running their own copy should update.

### Security
- Sign-in: someone who knew a person's email could keep it locked by entering wrong codes. A code now works only in the browser that asked for it, wrong codes lock only that browser, and a browser you have signed in from before keeps its own limits. Browsers new to an email share a limit on codes and wrong guesses, so new browsers don't mean more guesses.
- Billing (Stripe, on othor.ai): a paid plan starts only when Stripe says the money has arrived, not when the payment page is finished.

### Changed
- The "Too many attempts" message on sign-in says how many minutes are left.

## [0.61.12] - 2026-12-25

Everyone running their own copy should update.

### Security
- Sign-in: wrong codes sent at the same moment were not all counted, so more than five guesses could be made before the 15-minute lock. Each one is now counted, for the email code, the authenticator code and recovery codes (#333).
- A form or cookie holding a letter outside plain English in its security token gave an error page; it is refused like any other wrong token (#333).
- A member no longer sees a finding's Query and Run tabs, or the SQL behind an answer. Admins still do.

### Fixed
- A goal for a year that hasn't started added this year's remaining months to its projection. Only the goal's own months count now (#314, #315).
- A balance paid off part-way through a week or month kept the customer's old amount at the period's close, so the customers added up to more than the total. It closes at 0 (#318, #319).
- A region, product or customer with no sales in a month was left out of the check for a loss hidden inside a steady total. It counts as a fall to 0 (#316, #317).
- Google Sheets: a header such as "Sales (₹ in lakhs)", "(Rs. in Lakhs)" or "(INR Cr)" is read in lakh or crore, not in single rupees (#321).
- A version written with dots, such as 1.0.2, no longer loses its zero in text (#322).

Nights already made replay as they were.

### Thanks

- [@half-Blood-Prince-2005](https://github.com/half-Blood-Prince-2005) (#315, #317, #319), [@joyantaghosh](https://github.com/joyantaghosh) (#321) and [@swayamshoubinsahoo](https://github.com/swayamshoubinsahoo) (#322): the fixes above.
- [@subhodip012345-jpg](https://github.com/subhodip012345-jpg): the sign-in report (#333).
- [@skaqibit](https://github.com/skaqibit): checking #315.

## [0.61.11] - 2026-12-25

Everyone running their own copy should update, above all if more than one admin signs in.

### Security
- An admin could change the address of a saved Azure OpenAI model, or of a connected database, and leave the key or password empty: the saved one was then sent to the new address. A changed address now needs its own key or password.

### Fixed
- `othor replay` of a night made before 0.61.9 said it differed when the night had tested how much a few customers carry. The numbers were the same: only the check's version was recorded wrongly. Such nights replay byte for byte again.
- Google Sheets: in a US sheet, a column of dates that could each be read two ways (1/1/2026, 2/1/2026 … 12/1/2026) was read day first, so twelve months became twelve days in January. Othor AI now asks Google which day the sheet holds. A connected sheet is read right from its next night (#310).
- Google Sheets: a column holding both 11/21/2026 and 22/12/2026 lost the second date. Both are read, and the tab is marked for you to check (#308).

### Thanks

- Ashfaque Jahan ([@jahanaj098](https://github.com/jahanaj098)): security report sent privately (the model key).
- [@ArrebolWind](https://github.com/ArrebolWind) (#308) and [@prrix999](https://github.com/prrix999) (#310): the Google Sheets date reports; [@forsakenhug](https://github.com/forsakenhug): reproduced #310.

## [0.61.10] - 2026-12-25

Anyone running the Enterprise Edition with members should update.

### Security
- Enterprise Edition with members: a member who may open a brief could open any number's panel over it, with its chart and query, by changing the address. The number panel is for the super admin and admins only, and a member's brief tiles are no longer links.
- Enterprise Edition with members: when a brief that covered more was narrowed to a member's part, they could also read its older, wider issues, on the page, in the PDF and on Home, the Action plan and the briefs' list. A member now sees only the issues made for their part.

### Thanks

- Ashfaque Jahan ([@jahanaj098](https://github.com/jahanaj098)): two security reports sent privately.

## [0.61.9] - 2026-12-25

Everyone running their own copy should update.

### Security
- Enterprise Edition with several companies on one install: a company's super admin could see and replace the licence every company there runs on. The licence is now the operator's alone, set with `OTHOR_LICENCE` or the licence file; Settings › Licence and the System Health light stay on an install with one company.
- Google Sheets: anyone signed in to a company who can open its data sources could get the Google access token of the colleague who connected a source (it reads only the spreadsheets that colleague picked). Now only the person who signed in to Google gets it.
- Personal columns named in camelCase (`customerEmail`, `phoneNumber`, `dateOfBirth`, a table called `EmployeeDetails`) are recognised as personal, as `customer_email` always was, and so is `salary_amount`. Columns scanned earlier are marked on update and their stored statistics cleared. A number built on such a column stops until it's changed to use another.

### Changed
- The Concentration check (version 2) needs six periods whose total isn't zero. Earlier nights replay as they were made.
- CONTRIBUTING shows how to run the sample company and replay its night in the app's container ([#288](https://github.com/othorai/othor-ai/issues/288), [PR #299](https://github.com/othorai/othor-ai/pull/299)).

### Fixed
- A nightly run no longer stops when a number's total is zero in every period ([#290](https://github.com/othorai/othor-ai/issues/290), [PR #303](https://github.com/othorai/othor-ai/pull/303)).
- Google Sheets: a four-digit amount with a currency sign and no thousands separator ("₹1250") is read ([#286](https://github.com/othorai/othor-ai/issues/286), [PR #297](https://github.com/othorai/othor-ai/pull/297)).
- Google Sheets: a refund in brackets, "(-500)" or "(₹-1,250.50)", stays negative ([#293](https://github.com/othorai/othor-ai/issues/293), [PR #302](https://github.com/othorai/othor-ai/pull/302)).
- Google Sheets: a tab shortened to above its saved header row is reported instead of stopping the read ([#287](https://github.com/othorai/othor-ai/issues/287), [PR #298](https://github.com/othorai/othor-ai/pull/298)).
- Google Sheets: "FY27" in a tab's title puts January to March dates in the right year for the company's financial year ([#295](https://github.com/othorai/othor-ai/issues/295), [PR #301](https://github.com/othorai/othor-ai/pull/301)).

### Thanks

- Ambikesh Mishra ([@ambikeesshh](https://github.com/ambikeesshh)): security report sent privately (the licence).
- Ashfaque Jahan: two security reports sent privately (the Google token and personal column names).
- Mohamad Shafeez ([@mohamad-shafeez](https://github.com/mohamad-shafeez)): the report and fix of the run that stopped on zero totals ([#290](https://github.com/othorai/othor-ai/issues/290), [PR #303](https://github.com/othorai/othor-ai/pull/303))
- Rupam Ghosh ([@rupamghosh2006](https://github.com/rupamghosh2006)): three reports and their fixes: four-digit amounts ([#286](https://github.com/othorai/othor-ai/issues/286), [PR #297](https://github.com/othorai/othor-ai/pull/297)), the shortened tab ([#287](https://github.com/othorai/othor-ai/issues/287), [PR #298](https://github.com/othorai/othor-ai/pull/298)) and the CONTRIBUTING steps ([#288](https://github.com/othorai/othor-ai/issues/288), [PR #299](https://github.com/othorai/othor-ai/pull/299))
- Ashish Ponkiya ([@ashishponkiya](https://github.com/ashishponkiya)): refunds in brackets ([PR #302](https://github.com/othorai/othor-ai/pull/302)), reported by Nameet Kumar Behera ([@NBPkiller143](https://github.com/NBPkiller143)) ([#293](https://github.com/othorai/othor-ai/issues/293))

## [0.61.8] - 2026-12-24

### Security
- A name from your data can no longer add attributes or markup to a page. On the Business Model page and in Look back, a specially written number or column name could make an admin's browser send a request as that admin. Everyone running their own copy should update.

### Fixed
- Edit brief: switching an area off under "Findings come from" is saved as you set it.

### Thanks

- Ambikesh Mishra: security report sent privately.

## [0.61.7] - 2026-12-24

### Changed
- [REWARDS.md](REWARDS.md): there is no waiting period between pull requests, rule 9 is new, and the real-data paragraph says exactly what an AI model is given.

### Thanks

- Ambikesh Mishra and Mohamad Shafeez ([@mohamad-shafeez](https://github.com/mohamad-shafeez)): security reports sent privately, fixed in 0.61.3.

## [0.61.6] - 2026-12-24

### Added
- A guide to adding a statistical check, with a small worked example that is built and tested: [docs/adding-a-check.md](docs/adding-a-check.md).

### Changed
- Enterprise Edition, on Stripe: monthly or yearly is picked on Stripe's payment page, not in the app. The switch there is set by hand on each monthly price in the Stripe Dashboard (the price, Upsells, its yearly price).

### Fixed
- `othor demo` run without Docker finds the sample databases at the addresses in `OTHOR_SAMPLE_*_URL`, and says so and stops when it can't read one, instead of making an empty brief.

### Thanks

- [@ASURAA777](https://github.com/ASURAA777): the guide to adding a check ([PR #282](https://github.com/othorai/othor-ai/pull/282))
- Gaurav Tiwari ([@Gauravtiwari31](https://github.com/Gauravtiwari31)): the sample databases outside Docker ([PR #284](https://github.com/othorai/othor-ai/pull/284))

## [0.61.5] - 2026-12-24

### Changed
- Enterprise Edition, on Stripe: changing a paid plan names the change on its button ("Upgrade to Scale 1,000") and says what it adds to the next bill, or that it starts when the plan renews; Stripe's page then opens at confirming that change.
- Enterprise Edition, on Stripe: on a yearly plan, an added user, a bigger size and an upgrade are charged at once for the rest of the year, not at the next renewal. Monthly plans are unchanged. After updating, run `othor admin stripe sync --apply` once.
- Billing & plans: shorter lines on the Growth and Scale cards; on a phone, What you use lines up on the left.

### Fixed
- Enterprise Edition, on Stripe: the same change of users made twice in a day (someone added, removed, then added again) always reaches Stripe.

## [0.61.4] - 2026-12-24

### Changed
- The upload step in setup, and the document upload beside your metrics, say what the AI model is given: PDFs and images in full, the text of Word, text and SQL files, and only the column names of Excel and CSV files. Nothing is shown on an install with no AI model.
- The README and every page say exactly what is stored: a database's tables are never copied, only results are kept. A Google Sheets tab or a list read through an API can't be queried where it is, so it is stored, without its personal columns. A Look back report keeps the rows it was made from, encrypted, until the report is deleted.

### Security
- Uploaded Excel and CSV files: personal columns are found at least as strictly as in a Google Sheets tab. A plain "Name" column is left out in a sheet or file about people ("Staff list", "contacts.csv"), a header is looked for in the first 50 rows (was 15), and SAP's own personal columns and tables about people are left out.

## [0.61.3] - 2026-12-24

### Added
- Sign up first: sign-up asks only for your name and work email (or Continue with Google, where an install has Google sign-in set up), then, once the address is confirmed, how to start: explore a sample company (on othor.ai: Start free demo, straight to the sample with no second code) or set up your own company (Start free trial). An install without samples goes straight to the company name. Nothing is stored until you choose.
- othor.ai only: an optional "How did you hear about us?" on Contact us, kept without the email address. A self-hosted install never asks.
- othor.ai only: the sample sign-up's wait opens the sample by itself once it is ready, with no button; while it loads, slides teach the company and Othor AI, the time so far sits top right, and the company's line under the bar gives its sales a year and its people.
- Sign in with Google: othor.ai's Sign in and a company's own sign-in page offer Continue with Google where an install has Google sign-in set up. One company signs you in to it; with more than one, you choose the company; a Google account with no company goes on to sign up. Two-step sign-in still asks.
- othor.ai only: the home page's first fold reads "Start your day like a head of state." over a photo of a head of state's desk, one of two shown side by side (picked on the server from the day's anonymous visitor count, no cookie), with the counts per photo on the visitors page. `OTHOR_SITE_HERO_AB` (`on`, `off`, `a`, `b`) stops or holds the test.
- A third sample company, Lamp Software (US software and services: sales, support and finance data), offered in the sample sign-up once an install names its template.

### Changed
- Every page, the README and the setup screens say exactly what happens to personal columns: they are found by name and left out, never stored, never shown, never used in a number and never sent to an AI model. "Never read", as written before, was not right for Google Sheets, where the whole tab is downloaded and those columns are then dropped.
- Enterprise Edition: paid plans are priced per user a month (owner, 23 Dec 2026). The size picked on Billing & plans (the numbers watched) sets the price of one user, with any number of users and no minimum: Growth $5.00, $10.00, $12.50, $15.00 or $25.00 a user a month (₹500 to ₹2,500, GST on top) and Scale 1.5 × Growth. A card shows one user's price; the bar and the suggested plan show the total for the company's users now. A paid plan no longer limits how many people can be invited; Free and the 14-day free trial are for one person, and inviting a second person during the trial says "The free trial is for one person. Buy a plan to add your team.", linking Billing & plans. Prices in dollars always show cents.
- othor.ai only: the free trial is described as "for one user" wherever the site names it (the Free card, the pricing FAQ, the Start free line on every page, /llms.txt). /pricing, /pricing/numbers, the home and /data-teams pricing card, /llms.txt and /llm-info quote per-user prices ("/user/month" on the paid cards, "Any number of users, with members who see only their part"), Growth's line reads "Everything in Free, with forecasts, Data Spy and dashboards for your teams.", Enterprise is for more than 10,000 numbers or a group of companies, and the company-size card above the plans has more room and a hairline border.
- Enterprise Edition, on Stripe: a paid subscription is for the company's people. Checkout is for the people now, with no quantity to type; adding someone on People raises the subscription by one user (charged for the rest of the period on the next invoice) and removing someone lowers it by one (a credit on the next invoice, never a cash refund), each change sent once and recorded in the audit log. When the numbers watched outgrow the plan's size, the subscription moves to the next size's price at once, prorated; when they fall to a smaller size, it moves down at the next renewal, never mid-period. The users are unchanged either way. On Stripe's page an upgrade takes effect at once and a downgrade or a shorter cycle at the end of the period paid for. Billing & plans shows "12 users × ₹1,250 = ₹15,000 a month", users added since the last invoice, and Manage people; Stripe's own page changes the plan or cycle, never the number of users. `othor admin stripe sync` makes the per-user prices, moves each lookup key to its new price and archives the old one, and sets up that page. A migration adds `company.billing_seats`. Without `OTHOR_BILLING=stripe` nothing of this runs.
- othor.ai only: the terms and the cancellations and refunds page say how per-user billing works: users added during a period are charged on the next invoice; users removed are a credit, not a refund in money.

### Fixed
- Choose a company's "Start a new company" row shows its plus in the soft blue, apart from the companies' initials.
- On a phone, Billing & plans' size picker wraps onto a second line, so "More than 10,000" is never cut off at the screen's edge.
- Choose a company (Continue with Google) offers "Start a new company", and Continue with Google on Sign up shows your companies with it instead of signing you straight in: before, someone with companies had no way to make another.
- The sample's wait turns its slides on a computer set to reduce motion too (only the slide-in is dropped); before, it stayed on the first slide.
- Account sessions name Edge and Firefox on iPhone, Edge on Android and Samsung Browser, which showed as Chrome or Safari before.
- `make dev` prints the ports the app and mail actually got, also when they are set only in `.env`.
- `make doctor` tells WSL 1 from WSL 2 by the kernel alone, so a recent WSL 1 is no longer taken for WSL 2.

### Thanks

- Suyash Khanal ([@SuyashKhanal12](https://github.com/SuyashKhanal12)): the ports `make dev` prints ([PR #225](https://github.com/othorai/othor-ai/pull/225))
- Abhijit Dalal ([@abhijitdalal26](https://github.com/abhijitdalal26)): Edge on Android and Samsung Browser in Account sessions ([PR #230](https://github.com/othorai/othor-ai/pull/230))
- Mrityunjay Chaudhary ([@Mrityunjay-Chaudhary](https://github.com/Mrityunjay-Chaudhary)): WSL detection in `make doctor` ([PR #233](https://github.com/othorai/othor-ai/pull/233))

### Security
- pypdf 7.4.2 (was 6.21.4): a crafted PDF uploaded at setup could make the PDF reader use too much memory.
- Google Sheets: a scan keeps no value from a personal column. Before, the rows shown while you check a tab's header, a column's total and its count of different values could include one, kept in Othor AI's own database and shown only to people in your company. The upgrade clears what earlier scans kept (migration 0059); database backups made before it still hold it until they expire. A name with a unit or note, such as "Salary (₹ L)", is now recognised as personal in every kind of source.
- BigQuery: a service account key is used with Google's own addresses only. A key that names another address is refused, one already saved included.
- BigQuery and Redshift: the read-only check covers more. BigQuery asks about every table, not the first 50 of a dataset; Redshift also looks for DROP, ALTER, TRUNCATE and ownership, reads in a read-only transaction, and refuses a login whose rights it can't list. A login accepted before may be refused at its next check: give it read rights only.
- ClickHouse: a connection never follows a redirect to another address.

## [0.61.2] - 2026-12-21

### Changed
- A spread finding's headline word follows the middle 80% its line shows: "Dispatch time spread at Coimbatore doubled from 14 Sep", with "The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before." Before, the word came from a different measure and could say "tripled" beside a small move (figure style 21).
- A brief tile whose week, or the week it is compared with, falls in a known pattern names it: "+378% vs week of 12 Oct · Diwali week" (figure style 21).
- Look back (Enterprise): a new report's FY27 figure is the goal forecast's own ("at today's pace ₹57.2 Cr against the ₹60 Cr goal"), the same on Forecasts and in the brief; its own estimate is behind the (i). Reports made before keep their words (#465, figure style 21).
- The Detailed Sweep report's "In a brief" step says its parts: "In a brief · 2 needing you, 6 still open".
- Forecasts (Enterprise): when a number's full forecast is paused, the page says goals use a simpler forecast from the same run, never "0 numbers forecast" beside a goal (#462).
- No Enterprise Edition tag on the app's pages or Settings rows: they sit in the menu's Enterprise group (owner, 21 Dec 2026).

### Fixed
- A Home brief card draws its headline finding's own chart, never another item's.
- A finding about two numbers that stopped moving together no longer shows empty Why?, Explanations and What moved first tabs (#468).
- A bucket of a breakdown is said after its number: "Overdue amount over 90 days", not "in Over 90 days" (#467, figure style 21).
- Pair charts say "per metre", never "per unit" (#472); chart descriptions for screen readers name the period ("each month, 12 months to Oct") (#470).
- Look back no longer suggests a share of the total for a per-unit rate (#463), and its share reasons name the part in its own words (#471).
- "rose +6.7%" reads "rose 6.7%"; "0 started and brought ₹0" reads "None started"; an Enterprise account no longer shows a plan's AI allowance (#473).
- External signals: no Check now on a paused account (#473). The builder's "No chart by design" note is no longer shown (#469).

## [0.61.1] - 2026-12-21

### Changed
- The Morning Brief's line under the headline says what moved first, then what held: the headline numbers outside their usual range, the bad way first, the two largest named in their tiles' own words and the rest counted, then the numbers that held ("Freight per case is 34% above its usual range and gross margin 1.9 points below; 2 more moved; cases shipped holds."). It never names the number the headline is about. Before, it named only the numbers that stayed put, sometimes the headline's own number, and never the ones that moved. Briefs made before keep their line (brief rules 19).
- A move and its parts are one group of figures again, in its words and on its chart's bars: "Net revenue moved −₹0.19 Cr: South −₹1.40 Cr, West +₹1.21 Cr", never "−₹19 L" beside "+₹1.21 Cr" (#440, figure style 20).
- The brief PDF tags each item in the words the page and the email use ("Fact", "Very likely", "Check this"), not "Measured" or "Needs confirmation" (#455).

### Fixed
- A line chart's values written on its lines (each line's last value, its highest and its lowest) are one group: What's ahead reads "₹5.23 Cr" beside "₹4.30 Cr", never "₹4.3 Cr" (#458).
- A pile-up under a limit says the limit and the band under it in one scale ("₹5 L … the ₹0.5 L under it"), and its chart's bands and limit too, never "₹50,000" beside "₹5 L" (#453).
- A two-sources chart is no longer drawn when every record checked has no match; it showed an empty "Matched · 0 orders" bar (#452).
- Also worth a look: a card with no money linked says how long it has been there ("New", then "Open · day N"), as a finding does, and a two-systems card's grey line says what the gap is instead of repeating its title (#455, brief rules 19).
- The brief PDF keeps the "Also worth a look" heading with its first card; it sat alone at the foot of a page (#454).
- The brief's headline, its line and its items' sentences use the font's own widths: "On-time" no longer reads with a wide hyphen (the tabular figures meant for columns of numbers also widened the hyphen, full stop and comma).
- Data Spy (Enterprise): a case opened from a missing-records finding ("11 customers still marked active haven't invoiced in 90+ days") is now titled "Why have these customers stopped invoicing?", not "Why did invoiced value move?". It no longer says the accounts carry part of "the rise". Its line says what the finding's Why? tab says: the same share, and "spread out" when no three accounts carry most of it. The case, its page stat and the Why? tab now read one set of facts from the trace (#447).
- Data Spy: the page's "Explained so far" no longer reads "of mid's rise". For quiet accounts it reads "of the quiet accounts' value", and for a change it uses the change's own direction (#448).
- Data Spy: What moved first shows each finding as the Sweep page words it today, with sources by their own names, never "your MySQL database". A reconnected source is shown by its name, not its key (#449).
- Data Spy: no case is offered or opened for a finding about how far values spread (a widening spread while the average holds), since a case would have nothing to follow. The Why? pills and the chat answer have no "Open a case" for it, and asking for one says why (#450).

## [0.61.0] - 2026-12-20

### Added
- `othor admin nurture --unhold EMAIL` lifts the hold on an address's trial emails (a `nurture.hold_lifted` event). A new `--hold` replaces the one before, so the latest hold counts, even when it is shorter.
- Two-step sign-in. Account › Two-step sign-in › Turn on shows a QR code and the key for an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…), takes one 6-digit code, then shows ten recovery codes once, with Copy and Download. From then on sign-in asks for the app's code after the email code, or a recovery code (each works once). Wrong codes follow the email code's rules: 5 tries, then a 15-minute lock. Turn off needs a fresh code.
- Settings › Security › "Everyone signs in with two steps", for the super admin and admins: anyone without it sets it up right after the email code, before any page, and can't turn it off while it's on. Where a company has admins and doesn't ask yet, Settings › Security and People show "Ask everyone to sign in with two steps" with the switch beside it.
- People (Enterprise Edition) shows "Two-step on" for each person who uses it, and an admin can reset a person's two-step (for a lost phone): an event, and an email to the person.
- Events `auth.two_step_on`, `auth.two_step_off`, `auth.two_step_reset`, `auth.two_step_failed`, `auth.two_step_locked`, `auth.recovery_used` and `settings.require_two_step`, in the Audit log's words.
- Migration 0057: `app_user` gains the encrypted authenticator key, when two-step was turned on, the last code step used and the lock; `recovery_code` holds each person's recovery codes as HMACs; `company.require_two_step`.
- One new package, `segno` 1.6.6 (BSD-3-Clause, pure Python), draws the QR code as inline SVG on our own page.
- External signals (Enterprise): "Let Othor AI add tested connections", one switch an admin turns on (Othor AI offers it as its suggestion line). While on, every suggested outside number is tested each night, and a connection that passes is added without Accept, listed under Added by Othor AI to Keep or Stop tracking, and marked "Added by Othor AI" under Connected. Members see the state only. Each change is in the audit log (migration e0018).
- The brief's Outside line has Stop tracking for an admin, in place, with Undo; the email's Outside line links to it in the app.
- Morning Brief: "Also worth a look", a part after the ranked items with at most three cards, never the lead (brief rules 18). It shows two kinds of finding the ranking leaves out. The first is two systems that disagree about some records, waiting for someone to say which system is right: the card is marked "Check this" and has Confirm, the two "… is right" replies of its Home question. Confirm is for admins only and works in place, with no reload; the answer is a Business Model record and an event, and the card then reads "Confirmed: … is right". The second is what Sweep › Also found lists (a number that moves before another, a pile-up under a limit, an average over two groups): these cards say "No money linked". The part is on the brief page, phones, the emails (HTML and text), the PDF and read-only links; links, emails and the PDF have no Confirm. A member sees the cards in their own scope and no Confirm. A night made by rules 1–17 replays as made.
- A two-systems card draws its records by days waiting (#434). In grey, the records not yet due, dated inside the limit, counted from the night's own check. In red, the overdue ones in bands of 15 days, each with its count and value. A dashed line marks the limit between them, and empty bands at the right end are left out. It replaces "Matched 0", which counted records the rule's filter had already moved on as unmatched.

### Changed
- `make doctor` names a `data/sample` path that exists but isn't a folder and says to move it aside ([PR #278](https://github.com/othorai/othor-ai/pull/278)), and no longer crashes on a port override with thousands of digits ([PR #268](https://github.com/othorai/othor-ai/pull/268)).
- `othor run` says that it sent no brief email, and why (paused, or the worker sends it); the demo's last line says to open the brief in the app ([PR #277](https://github.com/othorai/othor-ai/pull/277)).
- The Tailwind download in the CSS build retries a dropped connection or a 5xx three times, never a 4xx; the checksum still fails closed ([PR #276](https://github.com/othorai/othor-ai/pull/276)).
- The Watch form says "Who looks after it" and the Watching column "Looked after by", in place of "Owner".
- A field you type in (an input, a list to pick from, the code boxes, the typing box) has a clearer edge: 3.3:1 against white, as accessibility guidance asks for the edge of a control (it was 1.35:1). Buttons, chips and menus keep their quiet outline. Every background in the app's stylesheet now names its role (page, card, raised, field, control, or the inverse pair), the next step to dark mode.
- Sweep groups its findings by brief, as the night's facts place them: "In the Leadership brief" in the brief's own order (what it lists under "Also worth a look" last, under that label), each other brief, "Not in a brief", and "Also found" last and open, "Worth knowing, with no money at stake". Each finding shows its money line under its words and its chart in the white space beside them (under them on a phone), drawn compact from its `ChartSpec`. The tiles row, the three numbers and "What the words on each finding mean" are gone.
- Sweep's Detectors table is in two groups. Running shows each detector's icon, short name and plain name, its coverage and what it found today ("2 findings", "1 also found", "Nothing today", `figures.found_by_check`); Not running shows "Could not run" or "Not on" and what it needs. Twelve detector icons join the sprite.
- A Detailed Sweep report, from the soft button in Sweep's title row (`/sweep/report?run=N`, its own page, Sweep stays active): "362 tests on 14 numbers · 11 detectors (10 ran) · run 8:30 AM", then a funnel of where the night's tests stopped (all tests → tested for a move → strong enough on its own → big enough to matter → still held after testing all together → not left out by you → findings → in a brief → top of the lead brief), widths on a log scale, each step's chip opening its tests in place, and a table per stage: detector, number and part, what moved, money, p value and q value, each with its (i) and the exact value on hover ("p < 0.000001" below a millionth), "Show all N". The stages come from each test's stored gate reason (`othor/engine/sweep_funnel.py`) and add up to the night's sealed test count. A member sees their part only. The funnel is a new `ChartSpec` kind, `funnel` (docs/12).
- A member's tests count only tests in a pool that reports, as the night's sealed count does (`figures.tests_in_view`).
- The brief's Outside line names both numbers ("Brent crude oil price rose 45.8% in March · Fuel surcharge per case usually follows in about 3 months"), as does the finding on Sweep's and Home's cards, and its chart shows both lines by name, a dot on now and the month to watch shaded, with a legend above it on the page and in the email (brief rules 18). Earlier briefs keep their words and chart.

### Security
- The database and mail URLs (`OTHOR_DB_URL`, `OTHOR_SMTP_URL`) are secrets in the settings: no repr, dump or traceback prints the password they carry.

### Fixed
- othor.ai's visitor count records a sample company opened from the sign-up as a sign-up, with its source, as it does a company set up from scratch; sample sign-ups since 13 Dec had none.
- A goal due on 29 February (a fiscal year from March, in a leap year) is projected, and the night with it no longer fails ([PR #273](https://github.com/othorai/othor-ai/pull/273)).
- Google Sheets: a bracketed negative with a currency sign, such as `(₹1,200)`, reads as a negative ([PR #269](https://github.com/othorai/othor-ai/pull/269)).
- Goals and the Business Model document read a typed target in more of the ways people write it: lacs, a minus sign, "2.5×", per hour, per day, percent ([PR #270](https://github.com/othorai/othor-ai/pull/270), [PR #274](https://github.com/othorai/othor-ai/pull/274)).
- Drafted numbers: names ending in -es get plain plurals and singulars ([PR #271](https://github.com/othorai/othor-ai/pull/271)).
- AI usage counts read "1M" from 999,500 tokens, never "1,000k" ([PR #272](https://github.com/othorai/othor-ai/pull/272)).
- Ask Othor AI reads an approval limit written in millions, lacs or dollars ([PR #275](https://github.com/othorai/othor-ai/pull/275)).
- The brief's Share panel calls the super admin "Super admin", as People does, not "Owner".
- Two groups, one average (bimodal average, version 2): numbers made of whole values (days to pay, counts, prices in fixed steps) no longer read as two groups when they are one. Tied values are spread within their unit by a seeded draw before the test; version 1 fired on 55 of 100 such series with one group (#426).
- Two groups, one average: the split between the groups is fitted from 82 fixed starting points and the best fit kept, so the group shares and typical values are right where one start settled on a worse fit (the sample's days to pay: 75% at about 21 days and 25% at about 122, not 66% and 34%) (#427). A night made with version 1 replays as made.
- An Outside chart is drawn only from the same series and months as its words, so the two never disagree (#432).
- An outside number's name keeps its capitals in lower-cased text ("When Brent crude oil price rises", "Already testing: the Brent crude oil price", #430).

### Thanks

- [@ANDROIDHASSAN](https://github.com/ANDROIDHASSAN): the leap-day goal ([PR #273](https://github.com/othorai/othor-ai/pull/273)), bracketed negatives in Sheets ([PR #269](https://github.com/othorai/othor-ai/pull/269)), typed targets ([PR #270](https://github.com/othorai/othor-ai/pull/270), [PR #274](https://github.com/othorai/othor-ai/pull/274)), -es plurals ([PR #271](https://github.com/othorai/othor-ai/pull/271)), the "1M" count ([PR #272](https://github.com/othorai/othor-ai/pull/272)) and approval limits in millions and lacs ([PR #275](https://github.com/othorai/othor-ai/pull/275))
- [@ANUJZENDE2456](https://github.com/ANUJZENDE2456): `make doctor` with an oversized port ([PR #268](https://github.com/othorai/othor-ai/pull/268))
- [@Lakshit-Patel](https://github.com/Lakshit-Patel): retries for the Tailwind download ([PR #276](https://github.com/othorai/othor-ai/pull/276))
- Anirban Ghosh ([@kekubhai](https://github.com/kekubhai)): why the demo brief doesn't arrive in Mailpit ([PR #277](https://github.com/othorai/othor-ai/pull/277))
- [@reshamsai150](https://github.com/reshamsai150): `make doctor` and a blocked `data/sample` path ([PR #278](https://github.com/othorai/othor-ai/pull/278))

## [0.60.0] - 2026-12-17

### Added
- Paying through Stripe, on installs that set `OTHOR_BILLING=stripe` (othor.ai) with `OTHOR_STRIPE_SECRET` and `OTHOR_STRIPE_WEBHOOK_SECRET`. On Billing & plans the super admin's "Upgrade to Growth 400" goes to Stripe Checkout (the buyer's GSTIN collected; GST 18% on rupee checkouts through a Stripe tax rate, `OTHOR_STRIPE_GST_RATE`, and an optional export rate on dollars, `OTHOR_STRIPE_EXPORT_RATE`; our GSTIN and SAC code on every invoice, `OTHOR_INVOICE_GSTIN`, `OTHOR_INVOICE_SAC`), and `/billing/done` waits in place until Stripe confirms ("You're on Growth 400" with what changed). A paid plan shows its card (brand and last four digits, as Stripe reports them) and its invoices with Stripe's PDF, and changes on Stripe's own page (Change on Stripe). Admins see it read-only; members don't see it.
- Stripe's webhook, `POST /billing/stripe` (on any host): the signature is checked, each event is applied once (migration 0056), and every change of plan is in the audit log with the actor "stripe". A payment that doesn't go through shows a banner on Home and Billing & plans for admins and sends one email to the super admin; still unpaid 7 days later, the company moves to Free, with nothing deleted.
- `othor admin stripe sync` makes Stripe's products, prices and the two tax rates from the plan table (a dry run unless `--apply`; prints names, amounts and tax rate ids, never a key).
- Billing & plans: What you use shows Numbers watched (each number for each of its parts, as last night's run computed them; `figures.numbers_watched`), amber when over the plan's size; and Othor AI's suggested plan (`plans.suggest`: the size that covers the numbers, Scale when External Signals or MCP is used), with "Upgrade to Growth 400" opening the plans in place with it picked.

### Changed
- Billing & plans: the plans are hidden on every plan until See all plans (or Change plan) shows them in place, and a link to `/billing#choose` from another page shows them; sizes go to 10,000, with Enterprise shown only on "More than 10,000"; the bar's one button names the plan ("Upgrade to Growth 400", "Change to …" for a smaller paid plan).
- Billing & plans: "See plans" reads "See all plans" (also on Home's trial line, a locked feature and AI usage, all opening the plans).
- An install without `OTHOR_BILLING=stripe` (every self-hosted one) has no Stripe route and makes no Stripe call; `OTHOR_BILLING=plans` keeps buying through Contact us.
- Sign-up: a form sent back within 3 seconds is no longer dropped in silence. It comes back in place with what was typed and "Please check your details and press Create company again" (or "Send my code" on the sample's form), and the next press goes through; a filled honeypot is still dropped in silence.
- Website visitors (othor.ai): the sign-up steps also count the way picked (a sample or your own company), the own-company form (no longer a second "saw the sign-up form"), the sample's form sent, its code entered, the sample opened, a press asked again, and a bot dropped. Counts only, on the admin page and in the GTM summary.

### Fixed
- `HEAD /signup` (and every page) answers as `GET` does, without the body, not 404; a link that does something once (a sign-in hand-off, a stop or unsubscribe link, a shared link) is left out.
- An invitation link pasted with a trailing backtick, quote, bracket, full stop or comma now works.

## [0.59.0] - 2026-12-17

### Added
- Plans, on installs that set `OTHOR_BILLING` (othor.ai): one plan table (`othor/plans.py`) for the app and the website; a company's plan, its size and its end (migration 0055); a Billing & plans page below Settings for the super admin (admins read it, members don't see it); a feature the plan doesn't include asks for itself in place; the people and AI limits follow the plan; a trial ends on Free with nothing deleted. `othor admin plan` and `othor admin plans-start` set plans by hand. An install without `OTHOR_BILLING` (every self-hosted one) is unchanged.

### Changed
- On othor.ai, sign-up starts with one choice: two cards, explore a sample company (picked) or set up your own, and one button that follows the pick.
- The website's home headline and its three points are set a little tighter, the points 6 px apart.
- The weekly history test also checks 100 nights of the sample company against saved answers (`nights_100` in the golden file), beside the 10-night picture; only one figure differs from the 10-night answers, as the longer history expects.

## [0.58.0] - 2026-12-15

### Added
- On othor.ai, a visitor gets one "Your sample company is ready" email when their first sample copy has had its first night: what the company is, the day the copy closes (computed from the copy), where to start, how to set up their own company and three /demo videos. Not for a Start over copy, not to a person with a company of their own, and a self-hosted install sends none.
- The README's Thanks has a Community list for contributions that aren't code (posts, writing, talks, videos, ideas), and CONTRIBUTING has a "Contributing without code" section; no CLA is needed for these ([#255](https://github.com/othorai/othor-ai/issues/255)). Both link our Discord.

### Fixed
- `othor migrate`, the web server and a Postgres source no longer fail with "cannot use a string pattern on a bytes-like object" on a database encoded SQL_ASCII (Ubuntu's apt Postgres, locale C): they connect asking for UTF-8 text, and a source stays read-only ([#260](https://github.com/othorai/othor-ai/issues/260), [PR #266](https://github.com/othorai/othor-ai/pull/266)).
- A self-host backup whose database dump or data export fails no longer leaves a folder that looks complete: both files are written to a private staging folder and moved into place together, and a backup with the same time is never overwritten ([#262](https://github.com/othorai/othor-ai/issues/262), [PR #263](https://github.com/othorai/othor-ai/pull/263)).
- The company address review board at `/_components/screens/2a` is drawn from the sign-up page itself; it returned an error ([PR #264](https://github.com/othorai/othor-ai/pull/264)).
- In a public clone, `make test-fast` skips the three US sample stream tests that need scripts kept out of the open core, in place of failing ([PR #265](https://github.com/othorai/othor-ai/pull/265)).
- `test_the_cli_creates_lists_and_revokes` no longer reads a developer's `.env` (written by `make dev`), so it passes the same on a clean clone and after `make dev` ([#234](https://github.com/othorai/othor-ai/issues/234)).

### Thanks

- [@ASURAA777](https://github.com/ASURAA777): the report and diagnosis of the test that read a developer's `.env` ([#234](https://github.com/othorai/othor-ai/issues/234))
- [@ANDROIDHASSAN](https://github.com/ANDROIDHASSAN): Postgres on a SQL_ASCII database ([PR #266](https://github.com/othorai/othor-ai/pull/266)), the address review board ([PR #264](https://github.com/othorai/othor-ai/pull/264)) the open-core test skip ([PR #265](https://github.com/othorai/othor-ai/pull/265)) and every colour in the stylesheet through a token, the first part of dark mode ([#236](https://github.com/othorai/othor-ai/issues/236), [PR #258](https://github.com/othorai/othor-ai/pull/258))
- [@adhirajgaharwar](https://github.com/adhirajgaharwar): the report and diagnosis of the SQL_ASCII failure ([#260](https://github.com/othorai/othor-ai/issues/260))
- Anirban Ghosh ([@kekubhai](https://github.com/kekubhai)): the report and fix of the half-written self-host backup ([#262](https://github.com/othorai/othor-ai/issues/262), [PR #263](https://github.com/othorai/othor-ai/pull/263))

### Changed
- A finding where one part hid another charts exactly those two parts, every other part in one grey bar named by the breakdown ("6 other channels"), then the total: four bars for any number of parts. A finding that names no pair charts its three largest moves, then "N others". A bar's figure goes inside it when there is no room beside it. Nights made before keep their charts (figure style 19).
- The sample companies stand at the Business Model's full potential (level 3 of 3): each starts with two watches owned by the people who answer for them, and a visitor's copy carries them. Sunny Oak shows seven headline numbers (gross margin, on-time shipping, freight per case and days sales outstanding added) and has five goals (gross margin, days sales outstanding, net revenue a quarter and a month, beside the year's).
- Every colour in the app's stylesheet now comes from a named token in `theme.css` (49 colour and 8 shadow tokens added); nothing looks different. A guard stops a fixed colour coming back into `components.css`. This is the first part of dark mode ([#236](https://github.com/othorai/othor-ai/issues/236), [PR #258](https://github.com/othorai/othor-ai/pull/258)).
- The founder's trial emails are signed with the founder's full name (`OTHOR_NURTURE_SIGN_NAME`, else the sender's name), with a phone number below it when `OTHOR_NURTURE_PHONE` is set; the postal address at the foot is grey, set apart by a blank line, and mail apps no longer turn it into a map link. The note that offered a booking link asks for a day and time that suits instead.
- The founder's trial emails carry a plain HTML copy beside the text, so their links sit on short words: the footer's stop link reads "unsubscribe" and the signature "othor.ai", in place of full addresses. Still no images, no styling and no tracking; the text part keeps the full addresses.

## [0.57.2] - 2026-12-12

### Changed
- The founder's trial emails from the second on have plain subjects that say what each is about ("The numbers worth watching first", "Othor AI, ChatGPT and Claude on the same data", "Your trial ends on 26 Dec 2026"); no question in a subject to get it opened. The second and third open without a worry or a challenge.
- "A walk through your first week of briefs" goes only when the company has had a brief made; a trial with no source connected yet gets "Now or later: your call".

### Security
- The sign-up form can't be used to send spam: the code email to an address not yet confirmed names nothing the visitor typed; a person's or company's name is refused if it looks like a web or email address, runs over 80 characters, or holds emoji or symbols; and the form has a hidden field and a 3-second check that stop bots quietly (#375).

## [0.57.1] - 2026-12-12

### Added
- SAP Business One on SQL Server, read in place through the SQL Server connector (no new driver): its tables are recognised by name (OINV, ORIN, ORDR, ORCT, OJDT, OITM …) and the source is suggested the plain name "SAP Business One". S/4HANA and ECC tables are recognised too, read through SQL Server or Oracle where they run there.
- SAP's personal tables and columns (CardName, E_Mail, LicTradNum, Phone, NAME1, STRAS, TELF1, contacts, addresses, HR) are personal: never queried, sampled or sent to a model. They only add to the shared rules.
- Business Model drafts for Business One in code: net revenue, invoiced value, credit notes, orders, payments received, money owed, days to get paid and stock value; drafts until applied, the same with or without a model.

## [0.57.0] - 2026-12-12

### Added
- A welcome email when a free trial starts on othor.ai: sent once, at sign-up, to the person who signed up, with the day the trial ends and the day the data is removed unless they continue (both computed from the trial), the sign-in link, where to start, three /demo videos, two pages worth reading and the GitHub link. It is sent only where sign-up is open and trials run (`OTHOR_PUBLIC_SITE`, `OTHOR_SIGNUP=open`, `OTHOR_TRIAL_DAYS`); a refused send is logged and sign-up goes on, and the worker tries a failed one again for a day.
- The founder's trial emails: eight short plain-text emails during a free trial on othor.ai (days 0 to 16), to the person who signed up only, at most one a day, each once. They send only when `OTHOR_NURTURE_FROM` is set and only to companies created after `OTHOR_NURTURE_SINCE`, with a one-click stop link (`/emails/stop`), `List-Unsubscribe` and the postal address in the footer. `othor admin nurture` lists what is due and stops, holds or blocks them per company (migrations 0051 and 0052). A self-hosted install sends none.

### Fixed
- The Why?, Is it the data?, What moved first and Explanations tabs in a finding's panel always load on first open. A request that failed, dropped or never answered left the tab on its loading steps for good; it now asks again once by itself, then shows "This didn't load. Try again", which asks once more in place. A tab switched while its trace was being made no longer makes the trace twice (#364).
- The tests run on Windows: the sample sources' shared lock works on every platform, dates are written without the Unix-only `%-d`, and the sample Sheets files are read and written as UTF-8.
- The open core's tests skip the one test that needs the Enterprise Edition when it isn't installed.

### Thanks

- Anirban Ghosh ([@kekubhai](https://github.com/kekubhai)): the tests on Windows ([PR #228](https://github.com/othorai/othor-ai/pull/228)) and the open-core test skip ([PR #229](https://github.com/othorai/othor-ai/pull/229))

## [0.56.2] - 2026-12-11

### Fixed
- A Data Spy case opened from a step change now asks about the week the step happened and follows the same amount as its finding: it compares the weeks before the step with the weeks since, as the finding does. It asked about the latest week, with a different amount (#360).
- Data Spy's words agree when there is one account: "One account carries 74% of the rise", "It closes when Aravika Fashions invoices again", "it hasn't invoiced since 9 Sep". Every count of days says "days", so two figures no longer run together ("never more than 84 days"). "Case opened" shows the day the case was opened (#360).
- The Morning Brief email names a finding's state in the app's words (Fact, Likely, Unclear, Check this). It still said "Measured" and "Assessed" (#362).
- Data Spy's example question comes from your own numbers ("Why did receivables over 60 days in North rise in the week of 14 Sep?"), or is a general one. It showed the same sample question about South to every company (#362).
- The Weekly Digest names your sources as every other page does ("the ERP"), never by their database keys (#362).
- A new member's first brief is shown at its time in your company's time zone. It always said "6:00 AM IST" (#362).
- A number's chart on the Business Model page gives its last date as "11 Oct", not "2026-10-11" (#362).
- When the accounts Data Spy found moved more than the whole change, because others moved the other way, it says so in words, not "carries 120%" (#362).
- `make doctor` also counts a port as taken when another program listens on it only at 127.0.0.1. On a Mac such a port read as free, and `make dev` then failed to start.

### Thanks

- [@YashChaudhari999](https://github.com/YashChaudhari999): `make doctor` checks the loopback address too ([PR #226](https://github.com/othorai/othor-ai/pull/226))

## [0.56.1] - 2026-12-10

### Fixed
- Fewer false "moves ahead" links between numbers that both drift. The nightly lead/lag check (version 2) now compares week-to-week changes instead of levels: on two unrelated numbers that drift, the old check found a lead about 3 nights in 10. A lead is also judged on its own, against the other lead checks of the night, and must beat every one of the 999 shuffles (p ≤ 0.001); it no longer shares the night's false-discovery count with the other checks. Leads still show only in Sweep's "Also found". Nights made before the update keep the old check and replay as they did.
- The installer tries the image download three times before stopping; once, the image registry answered "Bad Gateway" for a moment and the install stopped at step 4.

### Changed
- On a Mac, a laptop install (`--local`) offers once to trust its own certificate in your keychain (macOS asks for your password), so the browser opens the page without a warning. Answer n to keep the warning instead.

## [0.56.0] - 2026-12-10

### Changed
- The installer gets the release as one archive (one request, with retries), and falls back to the files one by one if the archive doesn't come through. It shows each step's download as it goes.
- The README opens with the one command to try Othor AI on a laptop (Mac, Linux, or Windows with WSL 2).

### Fixed
- Through `curl … | sh`, the installer ended after starting Othor AI without printing the address: a `docker compose` call read the rest of the script from the pipe. The script now runs from a function called on its last line, and no `docker compose` call reads standard input.

## [0.55.2] - 2026-12-09

### Added
- Install in one command: `curl -fsSL https://othor.ai/install.sh | sh`. It checks Docker, downloads the release's files, writes `.env` with new secrets (readable only by you), starts Othor AI, waits until it answers and prints the address. `--local` tries it on one computer (https://othor.localhost, with the sign-up code and the briefs caught at http://localhost:8025), `--domain` and `--smtp` set up a server, `--internal` uses Caddy's own certificate, and `--sample` builds the Indigo Thread sample company from source. Running it again keeps your `.env`. See docs/self-host.md.

### Fixed
- The self-host images are published with every release (amd64 and arm64), and `.env.selfhost.example` names the current release. They had stopped at 0.32.0, and the example still named 0.24.0.
- On the Business Model page, Accept no longer moves the page 18 px: the browser's scroll anchoring is off during an in-place update until you scroll again (#347).
- The README lists all nine kinds of source, and the Discover row is named Dashboards.

## [0.55.1] - 2026-12-09

### Changed
- A finding where a few carry most of a number starts its next step in the same words as the finding: "Spread the load beyond your biggest branches: four branches now hold 61% of the claims paid", not "Win orders beyond your biggest customers". Customers keep "Win orders beyond your biggest customers". Nights made before the update keep their own words and replay as they did.
- On Home, a brief card whose top finding already leads another card shows its own next finding as the headline, with a small line above it, "Shares its top finding with Leadership", and counts its findings without the shared one ("2 more findings"). It said "Same lead as Leadership" before. Cards are compared on the finding each brief's headline names.

## [0.55.0] - 2026-12-09

### Added
- `make doctor` reads the `OTHOR_*_PORT` overrides from `.env` as well as from the shell, the way Docker Compose does (the shell wins). A port set in `.env` is checked instead of the default, and a taken or mistyped one names the line in `.env` to change.
- `make doctor` says when Docker refuses this user (permission denied on its socket) and how to fix it: WSL integration in Docker Desktop on WSL 2, the docker group on Linux. It also checks that `data/` and `data/sample` are yours, and gives the `chown` line when Docker created them as root.

### Fixed
- `make doctor` suggests only a port it checked is free: never another variable's port, never one it already offered to another variable, never past 65535. When none of the next hundred is free, it says so. A port override is a number only in ASCII digits.
- `make demo` seeds through the sample database ports Compose actually published, so `OTHOR_ERP_DB_PORT` and `OTHOR_SALES_DW_PORT` set only in `.env` work.
- `make test-fast` on a public clone after `make demo` no longer runs, and fails, the website plug-in's tests because of the empty `othor_site/` folder Docker leaves there.
- A model's sentence that puts a figure in a scale the input doesn't give it ("2 crore" when the input says ₹2 L, "5 million" for a plain 5) is dropped, as any other number the input doesn't hold.

### Thanks

- Kirubel Sentayehu ([@kira-1011](https://github.com/kira-1011)): `make doctor` reads the port overrides from `.env` ([PR #17](https://github.com/othorai/othor-ai/pull/17))
- [@anhad005](https://github.com/anhad005): `make doctor` suggests only ports it checked are free ([PR #219](https://github.com/othorai/othor-ai/pull/219)); an empty `othor_site/` isn't the website plug-in ([PR #220](https://github.com/othorai/othor-ai/pull/220))
- [@Swagathreddy08](https://github.com/Swagathreddy08): `make demo` seeds through the published sample database ports ([PR #78](https://github.com/othorai/othor-ai/pull/78))
- [@Pranay2603](https://github.com/Pranay2603): the README note on a root-owned `data/` folder ([PR #12](https://github.com/othorai/othor-ai/pull/12))
- Anirban Ghosh ([@kekubhai](https://github.com/kekubhai)): the number guard's scale check ([PR #83](https://github.com/othorai/othor-ai/pull/83))
- [@Aryanssingh6](https://github.com/Aryanssingh6): the WSL 2 report on Docker socket permissions behind `make doctor`'s new guidance ([PR #222](https://github.com/othorai/othor-ai/pull/222))

## [0.54.0] - 2026-12-08

### Changed
- A finding where a few carry most of a number names them in your Business Model's own words: "Four branches now hold 61% of the claims paid", not "Four customers", in its title, why it's easy to miss, its question and its chart. Its consequence reads "most of this number rests on these four" when they aren't customers; customers keep the order book's words.
- A check between two tables of one source names each side once: "107 first premiums have no matching policy after 7 days", never "first premiums in first premiums … in policies". Two different sources keep their names.
- A mismatch between two systems says "not a revenue figure" only when the amount is a sales one (orders, invoices, sales, revenue, billing, dispatches); premiums and claims read "This is a mismatch between two systems."
- Run numbers are no longer printed in plain text: the Dashboards header says when it was updated ("Updated today 6:00 AM"), a collection's write-up and its "This page" line keep the run behind their (i), Smaller changes and the Forecasts band drop it, and emails (the brief, the run alerts, the dashboard email and Big Picture) no longer show it. The run stays in each page's details.
- The brief email's footer reads "spec v2 · replayable · Unsubscribe"; the brief's full view starts its footer with the run link; a read-only link's footer reads "Details open read-only, without actions"; the first-run screens no longer carry a line under their title; the confirm step says "values from your sources".
- The brief PDF's page footer reads "spec v3 · replayable", as the email's: no run number and no "Every number is computed from your sources". The appendix keeps the run.
- A sentence that opens with a source's name starts with a capital: "The ERP has no churn status.", not "the ERP has no churn status.". A name's own casing is kept otherwise.
- Nights made before the update keep their own words and replay as they did.

### Thanks

- Jeswin Christie ([@NIGHTFURY609](https://github.com/NIGHTFURY609)): the Windows (WSL 2) setup note and the first self-host report ([PR #1](https://github.com/othorai/othor-ai/pull/1))
- Geetansh Goyal ([@geetxnshgoyal](https://github.com/geetxnshgoyal)): `make doctor`, the preflight check before `make demo` ([PR #7](https://github.com/othorai/othor-ai/pull/7)), and the report of the monthly AI-cap tests failing from 1 Dec ([issue #204](https://github.com/othorai/othor-ai/issues/204))
- [@Pranay2603](https://github.com/Pranay2603): the root-owned data/ folder on WSL and Linux ([PR #12](https://github.com/othorai/othor-ai/pull/12)), fixed by `make dev` creating data/sample
- [@kekubhai](https://github.com/kekubhai): the report on the MySQL and PostgreSQL read-only grant check (fixed in 0.44)

## [0.53.2] - 2026-12-08

### Changed
- Home opens about twice as fast on a company with a long history: it reads only the latest findings and the parts of past briefs it shows, and reads the Business Model's current version once per page instead of every stored version.
- The first page after the app starts no longer waits for its templates to be prepared: each web process prepares them in the background when it starts.
- Pages compress their responses (brotli or gzip) when no session cookie is sent, and hashed static files are cached for a year.

## [0.53.1] - 2026-12-08

### Added
- When a number's name says it is a percent ("(%)", "percent") but its unit is a count, To review suggests showing it as a percent. Accepting sets the unit; a number kept in points (3.5 for 3.5%) has its figures and its goals' targets turned into shares at the same time, so it reads 3.5%. Nothing changes until you accept.

### Changed
- A goal row in the Action plan (and Home's action plan) opens the goal's panel over the page: the number's forecast with the goal marked, the row's own pace, range and chance, and a quiet link to edit the goal in Business Model, its only action. Escape or Back returns to the Action plan. It opened the Business Model page before.

### Fixed
- A finding folded into another some nights ago that comes back on its own reads "Back again", not New, and keeps its first night.
- "Since last week" no longer lists a finding folded into another under Fixed or counts it as fixed: it is still open, under the finding it joined.
- The "Open items" chart in "Since last week" no longer marks a finding folded into another as fixed; its dots now match the list and the count.
- An action plan step says "Back again" like its item, in the brief, the email and the PDF (it said "Came back").
- A widening spread's chart names its line "average" with the line's own last figure, instead of two averages in one label ("average 4.3 d · 4.1 d"). The dated marker line no longer runs through the chart's labels, and its own label sits beside it.
- A figure written from a chart and from the stored results is recognised as the same figure on every platform, so it is shown in today's style on macOS too.
- Nights made before the update keep their own words and charts.

## [0.53.0] - 2026-12-08

### Changed
- A finding opens in one panel with at most six tabs: Finding, Why?, Explanations, What moved first, Is it the data? and Details (How it's calculated, The number, Query and Run). Case file appears once a case is open.
- The panel opens in place over Home, the action plan and the forecasts, shows its outline at once, and Back or Escape returns to the page underneath. Switching tabs doesn't add to the browser's history.
- How it's calculated says a change and each of its parts in the same way as the words do, with one unit for each money column and ₹0 for a part that didn't move. "Show all" opens the remaining rows in place.
- An explanation that would say more than a part's name, but can't be backed by the data, reads "Can't tell" and says what was checked.
- Snoozed, muted and resolved findings say so at the top of their panel and open from Sweep. Watch shows only when there is something to watch. History has one row for each night, and the panel of an older night stops at that night.
- A forecast's method and settings sit behind "In detail".
- Home: plain tags (Fact, Likely, Check this, Day N) on Home and Sweep, with the exact term one click away; sources named in plain words; no run numbers in plain text; actions that can't run are hidden; Dismiss sits inside its banner; "See all N" opens the rest of the suggestions in place; the action plan's rows count their days.
- The line under a brief's findings says how many more are in Sweep and how many of them got worse or are good news ("5 more in Sweep · 1 worse · 1 good news"), and links to Sweep, on the page, in the email and in the PDF.
- A source named in a finding's words, the panel and the chat is said in plain words ("the sales database", "the ERP") everywhere, from one list.
- Home, a brief, Sweep and a finding's panel write each finding's words once per page, and each page has a fixed budget of database reads that the tests check.
- Self-hosting asks for a server with 2 CPUs, 8 GB of memory and 40 GB of disk (was 4 GB of memory); the speed figures were measured on 8 GB.

### Fixed
- Suggested briefs list each reason once, keep only reasons about the numbers they cover, and are never named the same as one of your briefs or another suggestion. One already shown with a repeated name is taken off the list at the next night.
- A Data Spy case opened from a widening spread asks why the spread widened, in the week it began, not why the number fell. A date reads "on 3 Nov" or "in the week of 3 Nov", and the number's name is lower-cased within the sentence.
- A read-only link's finding panel shows no query, database name, run or owner action.
- Charts in the finding and forecast panels are drawn again at phone width so their labels stay readable.
- Sweep's word list is no longer inside a paragraph, so it no longer showed open.
- A finding that ranks clearly above the one kept at the top of a brief from yesterday now leads it, instead of the kept one staying first.
- What's ahead shows a percentage number (such as on-time delivery) and its range in whole percents ("96%", not "95.8%"), as the number's own tile does.
- What's ahead shows a small count with one decimal ("3.5", range "2.4–4.6") instead of rounding it to a whole number.

## [0.52.0] - 2026-12-06

### Changed
- Figures shown together read in one scale and with one number of decimals: a forecast and its likely range ("₹0.99 Cr expected, ₹0.86–1.12 Cr"), a "from … to …", and the parts of a change with their total ("moved −₹0.19 Cr: South −₹1.40 Cr, West +₹1.21 Cr"). A decimal place that is zero in every figure of the group is left out ("₹5.8–7.1 L").
- Every chart's axis and bar labels say their unit ("₹4.5 Cr", "−₹1.40 Cr", "10%", "50,000 m", "2.9×"), and the axis is as wide as its longest label.
- A dated label on a chart is in the chart's own scale.
- A forecast breach reads in one scale in its words and its chart: lakh only while every figure is under ₹1 Cr, crore as soon as one reaches it ("₹0.94 Cr against the ₹0.55 Cr expected (likely range ₹0.45–0.64 Cr)" beside "31 Aug · ₹0.94 Cr" on a chart that peaks at ₹1.02 Cr, never "₹94.2 L" beside it or "₹102 L" on it).
- Every figure is printed one way, from a value that knows what kind of number it is; nothing else picks its own format.
- A night made before the update keeps its own words; its charts show the units.

### Fixed
- What's ahead shows a rate as a percent ("97% expected, 94–99%"), never "1.0".
- A company that reports in dollars sees $ beside a typed limit in the Business Model.
- After a company changes its currency in Settings, the briefs already written show their forecast words (What's ahead's sentence and card, its chart, Big Picture's forecast cards, the email and the PDF) in the new currency at once, as their charts did; never "₹56.7 Cr expected" beside a "$541M" bar.

## [0.51.0] - 2026-12-06

### Changed
- One night, one set of facts: each finding's tag, how long it has been open, its place in each brief, the item that leads and the night's counts are worked out once when the night's run makes its briefs, kept with the run, and read by the brief, Home, Sweep, System Health, the email and the PDF. A night made before the update gets the same facts from its stored files when shown; nothing stored changes.
- The item that leads a brief is its first item, and the same item leads Home: the highest-ranked item that changed overnight (new, worse, back again, or better when that is the night's biggest change), otherwise the top item with how long it has been open. The email subject names it too.
- "Since yesterday" counts what the brief shows: its items and those still open.
- A brief's "Since yesterday" boxes show Better when an item got better.
- System Health counts findings that got better.

### Fixed
- A headline no longer says "Still open, day N" over an item tagged Better.
- A finding first told for one region and then for the company total keeps counting its days from the first night ("Open · day 7", not "day 2").
- A finding folded into another and back on its own reads "Back again", not New.
- "Still open" on the action plan and the headline say the same number of days.

## [0.50.1] - 2026-12-06

### Fixed
- Home, a brief's page, its email and PDF open quickly again after an update: a brief made before the update is written in today's words once, kept beside its night, and read from there (Home took up to 26 seconds after 0.50). After each start the worker prepares every company's latest briefs this way, after any other waiting work.
- A finding you added to a daily brief stays one of its items however long it stays unchanged; it no longer moves to "Still open" after a week. Earlier issues are kept as they were made.
- A finding's Query tab shows the query behind every kind of finding; a concentration, a forecast breach, a step change in a share and a relationship showed none. A relationship shows both its numbers' queries.
- A row of tabs keeps its place when you pick a tab that was scrolled out of view, on the brief, Sweep and every panel.

### Changed
- Home reads each connected source's numbers once, with fewer database queries.
- The brief page is calmer: "Send the updated brief" moved from a banner into the ⋯ menu (admins only), the date and its (i) sit at the end of the tab row, and the headline's line sits right under it.
- Section headings on every page read in sentence case, larger than the items under them, with a count beside one muted; panel sub-headings follow, one step smaller. Every "… →" link that belongs to a whole section has one size, weight and place.
- A What's ahead card opens its number's own forecast in the side panel, in place; All forecasts still opens the Forecasts page.
- The forecast panel no longer states how it was made in its foot, a brief's (i) no longer reads "Updated · Updated", and the ⋯ menu's entries line up.

## [0.50.0] - 2026-12-06

### Added
- Dashboards (Enterprise Edition): say what you want to see in one line ("Cash: weekly collections, days to get paid by region, what's overdue, the 45-day goal") and Othor AI lays out a dashboard from your Business Model's numbers: headline numbers, charts, the period and the split, with a preview drawn from last night's results. Switch a card on or off, see why one was left out, then Apply.
- Change a dashboard with one line: each card is marked Removed, Changed or Added before you apply. Add a card from a short list (no model needed), switch the period, drag cards into place, Undo any step.
- Share a dashboard: each person sees only their part ("2 of 11 cards"). Email it after the night's run on the days you choose, with the charts in the email and a PDF attached; Send a test to me.
- Members make dashboards from their part's numbers and apply their own; sharing or emailing one waits in an admin's To review.
- Ask Othor AI in the side panel for a dashboard and it drafts one: Open the draft takes you to Dashboards.
- People (Enterprise Edition): each person has a coverage page. Start from Othor AI's first guess, switch company totals, shared numbers and suggestions on or off, tick the places they cover area by area, and see "N of M numbers" change as you go; Preview their Home, then Save.
- Add to what a person covers in your own words ("also dispatch time at Coimbatore"): a single number, at one place if you say so, and nothing else of that area. Works without a model.
- Suggest a person: on Who covers what, a part nobody covers opens a draft for the person the Business Model names as its owner, with why; you add the email and invite.
- A member's Sweep counts the tests and each check's coverage over their own part, and says "an admin sets this up" where an admin has a step to take.
- A member's Forecasts: from the first night after they join, Othor AI forecasts each part they cover (for example Net revenue · North), shows the company goals they can see, and lets them suggest a goal for their own numbers for an admin to apply.
- One word, many ways to say it: a PDF from the Business Model's ⋯ menu lists each word Othor AI uses for where a number stands, the everyday ways of saying it that Othor AI reads as the same word, and what its checks do with each.

### Changed
- Discover is now Dashboards, in the same place in the menu. What Othor AI finds is under Found by Othor AI; your own dashboards are under Yours. Old /discover links redirect.
- More everyday wordings are now checked: "ahead of plan" or "beat the goal" reads as on track, and a goal shows one tag, On track, everywhere.
- A figure never shows needless zeros; a range or change whose two ends are the same is said once.
- Brief tiles say where a number stands against its usual range in plain words.
- Two numbers that stop moving together are described in plain words.
- What's ahead and Forecasts write a forecast and its range in one money unit.
- A figure in a sentence keeps its unit.
- A forecast's range is called its likely range on goals, What's ahead, Home, Sweep and Dashboards.

## [0.49.2] - 2026-12-06

### Changed
- People: a check quoted in "Who to add next" names its source in plain words (your own name for it, or "your MySQL database"), never its key.
- Audit log: each brief send names who it went to, so one send to two people no longer reads as the same send twice.
- A number shown in % says "a share, per period" in its panel's Kind, not "a total per period".
- Ask: a question about good news is never offered as "… should I worry?".
- Data Spy: Why? on a spread says it is about the spread, not the average, instead of "didn't move".

### Fixed
- A scan no longer fails, and the source no longer stays at "scanning", when a date column holds a value the database driver can't read (such as the year 10000): that column's range is skipped and the rest is scanned.
- System Health no longer reads a source's usual quiet day (no Sunday rows, read on Monday) as "100% fewer new rows".
- Data Spy shows a case's money in the company's currency, written by today's formatter.
- Data Spy's Explanations say a share's parts in their own unit (money), never as "points".
- The Action plan no longer bolds the "2" in a name like TiO2; Data Spy and Summary write the run number as "#0329", as every other page.

## [0.49.1] - 2026-12-06

### Changed
- Look back asks about a goal whenever its card doesn't say "On track" (at risk or off track), not only when it is less likely than not; its tag reads "Goal not on track".
- In a member's Business Model, a number that isn't limited to their places says "Whole company".
- Who covers what counts an open invitation until it is accepted: "Anil Kumar (invited)" instead of "Nobody yet".
- othor.ai: each feature's popup on the home page has a "Learn more" link to its Learn page, where one exists.

### Fixed
- A step in a weekly number with a yearly swing is found again; a number returning to a level it already held this year isn't reported as a new step.

## [0.49.0] - 2026-12-06

### Added
- Members (Enterprise Edition): a third role beside the super admin and admins. A member sees only their part of the business: the areas and numbers chosen for them, and, where a number splits by a place or group, only the values named for them (for example "Sales, North").
- People is its own page. One line ("Name, role, email") drafts the person: their areas, their places by plain name, their first brief and what they will and won't see, with a Member | Admin switch. Invite gives them their part and their first brief; Undo takes it back.
- Every page, partial, Othor AI answer and brief a member can reach checks their part on the server. A member's menu is Home, Action plan, Morning Brief, Sweep, Forecasts and a read-only Business Model.
- A member's Home has a band naming their part. Their snoozes and mutes are their own.
- A member's suggested change to the Business Model waits in the admins' To review, at the top with Apply and Not now, and is never part of Accept all.
- An admin can preview a member's Home, read only; each preview is logged.
- Who covers what: which areas and places have someone, and who to add next.
- Invitation emails and the join page say the role and the part ("as a member, for Sales, North").

### Changed
- Settings › People opens the new People page.
- The audit log names the role in an invitation and in a change to someone's part.

## [0.48.1] - 2026-12-05

### Changed
- Parquet files are written with zstd (smaller, read as fast).

## [0.48.0] - 2026-12-04

### Changed
- Numbers agree everywhere: Home, the brief, Sweep, Forecasts, the Weekly Digest, Discover, Look back, the Business Model, System Health and Othor AI's answers show each count and each goal the same way, worked out once.
- A goal reads one way on every page, email and PDF: "at today's pace ₹56.7 Cr against the ₹60 Cr goal".
- Five checks have plain names: "Stopped moving together", "Two sources disagree", "Outside its forecast", "Records went missing" and "A few carry most of it". Look back's "What Othor AI would have caught" uses the same names.

### Fixed
- Checks are counted only when they are switched on.
- Look back's goal suggestion now appears.
- Briefs, Weekly Digests and suggestions made before this release show today's figures and wording when opened; what was stored is kept as it was.
- A share's money is the money in its own part: the receivables over 60 days step now shows ₹34.0 L, the step in the money over 60 days, not in all open receivables (#289).
- The Business Model's goal proposal shows the same projection as the goal row.
- Othor AI's written sentences keep each status as worked out ("off track", "at risk", "on course"); a sentence that changes or drops one is not used.

## [0.47.2] - 2026-12-04

### Changed
- One week across the brief, Forecasts and Home: calendar weeks, Monday to Sunday (owner, 4 Dec 2026; replaces the rolling weeks of 12 Nov). Home and Forecasts name a past week "Week of 23 Nov".
- Home no longer shows the Data sources table; the Data sources page and System Health show each source.
- A quiet brief's email subject and preview line say the numbers are steady ("Quiet day · all steady", "2 of 5 numbers steady"), as the brief itself does, instead of "on plan".

### Fixed
- A goal the forecast can't call reads "at today's pace" on the brief, the Forecasts page and the action plan, so it no longer contradicts the forecast table.
- The Forecasts page says how many numbers it can call ("2 of 3 numbers are clear to call for the next week"), from the counts.
- What's ahead says when there is no trusted forecast, instead of repeating the last value as one.
- Sweep's count of tests and a finding's "after correcting" line agree, or say which tests each counts.
- Home's outside-numbers card counts the same suggestions as External signals.
- The Business Model's To review counts say what they count ("Accept 11 of 15").
- System Health counts the listed numbers and Sweep's own checks.
- "Watching since" is never after the night shown or the day the alert line was first crossed.
- Look back lists one report per question, counts the months a report reads, and keeps "+₹4 L" on one line.
- A suggested brief quotes the latest night's finding and says "Business Model".
- Discover skips a number the data can't move, instead of writing about a flat line.

## [0.47.1] - 2026-12-04

### Fixed
- The chat no longer quotes an older night's Big Picture as this morning's: it reads only the latest night's report, so its money matches the brief and Sweep (#279).
- The Weekly Digest shows a ratio as the brief does (2.9×, not 290%).
- "Is it the data?" counts only Business Model changes made on or before the night it explains, as that night's version had them.
- A finding's history shows one row per night, and a resolved night carries no old money.
- The brief's second line says a number is within its usual range, unchanged, or on track for its goal, instead of "on plan" next to goals that are off track.
- Why? shows a share's steps with the card's precision (3.2% → 3.8%).
- Look back and Home suggestions read plainly ("Primary sales from “No scheme” went from 83% to 99% of the total"), a closed quarter is tagged "Quarter closed", and the same move is suggested once.
- Plain names for checks: Step change, Widening spread, One part hid another, Two groups, one average, Looks like a data quirk and Moves ahead of another; Sweep's check squares show whole names.
- "Why it matters" in place of "Consequence"; the Big Picture and AI usage pages no longer state the app's rules; AI usage names every kind of work.
- Data sources: a source's row fits at desktop width, with Manage in view.

## [0.47.0] - 2026-12-04

### Added
- Data Spy cases (Enterprise Edition): ask why a number moved, on the new Data Spy page (first in the menu's Enterprise group), from the chat, or on a "Why?". The case is worked out in the side panel, then Othor AI looks at it again every night after Sweep and writes a line only when something changed, such as an account invoicing again or a known pause ending. A case closes by itself when the data answers it.
- A case's file: what's at stake, how much is explained, what closes it, each night's lines, and questions to people. A question goes to a member of the company in the app and by email; for anyone else, Copy. The answer is kept in the person's own words.
- Close a case as Answered, Not answerable or Stop; it is kept as it was when it closed, with a PDF.
- When a case changed overnight: a Data Spy card on Home, "Open cases" on the brief's page, and one short email in the morning.
- "Case open" shows in place of "Why?" on Sweep, the finding panel and the brief, and the case links back to its finding and brief item.
- At most 5 cases are open at once; the number is a setting. Only the super admin or an admin opens, asks or closes a case.

### Fixed
- In the chat, an answer now arrives smoothly: the working lines give way to it with a short fade, the panel scrolls to its start, chart bars grow in and table rows fade in (at once when reduced motion is on).
- In a breakdown answer, the rest of the customers summed together reads "All other customers" and always comes last; it is never read as one customer.

## [0.46.0] - 2026-12-04

### Added
- Data Spy (Enterprise Edition), "What moved first": on a finding, everything Othor AI saw change around it, on one dated line from 16 weeks before: other findings, the last orders of the accounts behind it, your answers and known patterns, Business Model edits, goals and sources reconnected. It says how long before the change each one came and whether the link was ever tested; it never says one caused the other.
- Data Spy, "Explanations": the usual explanations for a change (a few accounts went quiet, billing running late, the time of year, accounts moved to another group, the data, and prices and items where the Business Model has a quantity for the number), each checked against the numbers and marked Consistent, Ruled out or Can't tell, with what decided it. With a model on, Othor AI adds up to three more. "Suggest another" tests your own line in place; a line no check can test becomes a question for a person. Only the super admin or an admin adds one.
- Each brief's top items get their line-up every night, after the run. `othor spy replay <trace id>` makes a trace and its line-up again from what is stored and says whether they match.

### Changed
- Recent chats have short titles told apart: Othor AI's own questions read "<finding> · what’s behind it", and a second chat with the same title gets "(2)".

### Fixed
- With no model, Othor AI's own "From last night" questions are answered from the finding they name, instead of "Which one do you mean?".
- "Why did it move?" for an average or a rate no longer shows its parts as adding up to the change: no contribution chart, an Overall row, and a line saying so.

## [0.45.1] - 2026-12-04

### Fixed
- A rupee goal under ₹1 Cr (freight per litre, ₹3.10 by 31 Mar) shows its figures and the gap in the action plan to its own paise: "down by ₹0.47", where it read "down by ₹0".
- A spread in a share or a count (first-pass QC rate) says how its middle 80% widened, where it read "the slowest tenth still take about 100.0%" (#129).
- What's ahead shows a percent as a percent: "92–100% expected", where it read "0.9–1.0" and "1.0 expected" (#131).
- Look back opens when a breakdown has no column of its own; it showed an error page (ABG demo).
- Why? splits a count in its own unit: scans by zone read "+80", where they read "+₹80".

## [0.45.0] - 2026-12-04

### Added
- Data Spy (Enterprise Edition), "Why?": on a finding or a brief item, the change is followed step by step (the company, the part that carries it, what that part's change is made of, the accounts behind it) until one answer explains most of it, with how each step was worked out. Each brief's top four items are worked out every night, after the run, so they open at once; each one replays from what it was made from.
- Data Spy, "Is it the data?": whether last night's read came on time, whether the rows look normal, whether records arrived late, and whether how the number is worked out changed. When it is possibly the data, it names the Business Model entry behind it and drafts the fix.
- After a "Why?": watch the accounts it stopped at, a question to copy for the person who would know, or add the finding to a brief, each a draft in place. Only the super admin or an admin applies a draft.
- The chat panel widens: drag its left edge, from its usual width to 60% of the screen; the width is kept in the browser, and a double-click puts it back.

### Changed
- The chat keeps the open conversation: going back, closing and reopening the panel, or another page brings back the chat you were in. Every answer lands with its question at the top; a clicked question shows at once; while an answer is coming, the other suggestions wait. A new chat opens on the box and last night's questions alone. The box grows to six lines.
- "Compare with last year" compares the same week, day or month a year back, and says so when last year isn't stored; a week or day from another year shows its year. A month named in a question means its latest complete week or day, and a follow-up keeps the period it follows.
- Two figures from the same system that differ are named by what each is ("Collections and bank credits in ERP differ by …"), in Sweep, the brief and Home's question; runs sealed before replay with their own words. Discover's cards name their source and table in plain words.
- Pill text in the chat is at normal weight.
- A known pattern covers only the numbers it names: a plant's or a customer's pattern covers that place's numbers, and one that names neither covers none. Home asks which numbers such a pattern explains, with a suggestion. Before, it covered every number, and could hold back an unrelated change in its dates.
- A week (or a day) counts as covered by a known pattern when the pattern's dates hold most of it (4 of its 7 days); one day of overlap no longer covers a week. Runs from before this version replay unchanged.

### Fixed
- Day figures in the chat keep their part of a day ("+0.1 d", never "+0 d" beside a long bar).
- With the chat panel open, one click on the side menu opens the page, and opening a page from the chat no longer flashes one page over the other.
- Charts keep their size in the wide panel; a phone shows every column of a finding's accounts table.
- The chat's progress lines come in the order of the work.
- A "no real change" row in "Why?" is written in its step's unit, not in whole rupees.

## [0.44.1] - 2026-12-03

### Changed
- The chat's suggestions are pills: after an answer, a question to ask next is a light-blue pill and a place to go is a white pill with an arrow; a new chat's "From last night" questions are pills too, with each figure on hover. The labels and helper lines around them ("Not quite right? Tell me", "Enter to send") are gone; Enter still sends. The questions name sources by their plain names.

### Removed
- The Summary page. Its figures are in the Morning Brief, Big Picture and Discover; /summary now opens Home, so old links still land. The page's saved layout is kept in the database, unused.

## [0.44.0] - 2026-12-03

### Changed
- The check for "the week a number's level moved" now allows for numbers that carry over from one week to the next, as receivables, stock and balances do. Before, such a number wandering on its own could be reported as a change far more often than the check promised (about one clean number in four for a strongly carried-over one, instead of one in a hundred); now it is about one in a hundred whatever the number. A real change is still found, with its week. The level "before" is now the level just before the change, not an average that could reach back past an earlier change. Nights already run keep their results exactly as they were made.
- In the sample company, the August step in overdue receivables is now reported on the share over 60 days (about 9% to 14%), the step that was planted, and the amount over 60 days in rupees shows as above its expected range.

- The check for "a spread widening while the average holds" always pays for having searched the last eight weeks for the start, as it always said it did; before, a widening with no clear start, or one under four weeks old, was tested without that correction and could be reported a little too readily. Nights already run keep their results.

### Fixed
- A "two numbers stopped moving together" finding still open now measures its figures (how closely the two moved before and since, the change in one per unit of the other, and the money) from the date its words name, so "+8%" in the sentence is the gap the chart draws.

### Security
- Test connection now refuses every login that can change data, however the database grants its rights. On MySQL, rights on a database written with an escaped underscore, a wildcard (`shop%`), or a quoted name with a space or a dot were not seen; on PostgreSQL, a right to change some columns of a table was not seen. A grant line the check can't read now counts as a write. Othor AI never writes to a source, so no data was at risk. Reported by Anirban Ghosh (@kekubhai).

## [0.43.5] - 2026-12-02

### Fixed
- A "two numbers stopped moving together" finding names one date everywhere: its title, its question and its chart now agree, and "tracked … for N weeks" counts the weeks the check tested, not the whole history.
- Charts of metres show metres ("1,00,034 m"), not lakh with no unit.
- Every value written on a chart (the line ends, the highest and lowest, the hover) carries its unit and the chart's own scale.
- The Action plan no longer sits alone on a nearly empty page of the brief's PDF.

### Security
- A person's or company's name can't be a web address, an email address or markup any more (sign-up, company rename, your account, joining by invitation), so no name turns into a link in an email.

## [0.43.4] - 2026-12-02

### Added
- Six more databases can be connected and read where they are, the same way as PostgreSQL and MySQL: SQL Server, Oracle, Snowflake, BigQuery, Redshift and ClickHouse. Each connect panel shows the exact statements to create a read-only login for that database, and a login that can change data is refused. Snowflake takes an account, warehouse and role, with a password or a private key; BigQuery takes a service account's JSON key, kept encrypted like a password. Every driver is inside the image: nothing extra to install.
- Enterprise Edition: **Another system (API)**. For a system with a JSON API and no ready connector, say what to read (and, if you like, paste its documentation's address or a sample answer); Othor AI drafts the connector, a quick try shows how many records it finds, and nothing is saved until you apply it. Every call only reads, personal fields are left out, and the connector can reach only that system's own address. Without an AI model you fill in the same form yourself.
- `make doctor` checks a machine before `make demo`: Docker with its daemon answering and Compose v2, uv, `make`, WSL 2 on Windows, and the six host ports (each `OTHOR_*_PORT` override honoured). It prints one line per check, says the command or setting that fixes each problem, and exits non-zero when it finds one. It needs only Python's standard library, so it runs before anything else is installed.

### Fixed
- Enter in a Business Model chat shows what you wrote straight away, with a "Working on it…" line under it, while Othor AI drafts the change. Before, nothing moved for several seconds and it looked as if Enter hadn't sent.
- The Business Model chat takes a definition said in plain words, such as "Net revenue is invoiced value minus rebates (cost_ledger account 4410)". It shows the change before → after, or says the definition is already as you describe it.
- Links that open a side panel no longer show a spinning cursor or fade while the panel opens.
- `make demo` on Linux and WSL no longer stops at the seed step with `PermissionError: ... 'data/sample/sheets'`: `make dev` now creates `data/sample` before starting the containers, so the folder belongs to you rather than to root.

## [0.43.3] - 2026-12-02

### Changed
- Ask Othor AI lives in one place: the side panel opened from "Ask Othor AI" in the top bar, over whatever page you are on. A new chat shows a heading, the typing box ready to type in, and four questions from last night's results, each with a short line on what it is about. "Recent" in the panel's header lists your chats (Today and Earlier, one line each, with search and New chat); a tap opens one. There is no "Open in full chat" any more.
- Answers read like a note from an analyst: the answer to your question first, then why in two or three sentences, then one table, chart or row of figures (always with units and the names you use), any change Othor AI drafted for you to apply, and "What to do next" (places to go and questions to ask next). "How this was worked out" and "Not quite right? Tell me" sit quietly underneath. Short replies are plain text with a link.
- While Othor AI works, one line says what it is doing and changes in place; Stop sets the question aside. Enter sends; Shift+Enter starts a new line.
- There is no "On this page" box to tick any more. Othor AI works out what your question is about: if it names something on the page you are on (a finding, a brief, a goal, a figure) or says "this" or "here", it answers about that; if it names another page or something that lives there (Forecasts, Sweep, Look back, a brief's name), it answers from that page and links it ("From Forecasts →"); otherwise it answers from the whole of last night.
- The other places Othor AI helps (fixing a source during setup, a conflict between files, the setup decisions, Change with Othor AI and To review on the Business Model page, Suggested and Questions for you on Home) now look like the answers in the side panel: the same type, small blue labels, before → after cards, your messages in a grey bubble and "Enter to send" in the typing box. Nothing moved and every button is where it was.

### Fixed
- The move-together chart in Questions for you no longer cuts off its axis labels, and its axis says what the numbers are ("Week of 3 Aug = 100").
- What Sweep found reads properly when nothing was open before ("All 8 are new." instead of "8 new, 0 still open.").
- Othor AI no longer offers "Is Other's drop a one-off?" for a catch-all group such as Other or Unknown.
- A waterfall chart with nothing to draw shows an empty chart instead of an error page.
- A forecast breach in a brief with too little forecast history for its line (for example "Order value came in 69% above its forecast for the week of 23 Nov") now shows a bar of the range that was expected, the expected value and where it came in, instead of an empty chart area. An item with no chart has no chart area at all, on the page and in the email. Briefs made before keep how they were made.
- A monthly goal draft no longer shows your yearly goal struck through: its pace reads as a plain comparison ("Same as the yearly ₹60 Cr goal, checked each month"), because the yearly goal stays.
- What Sweep found, asked in the chat, sums up the list (how many, how many are new, the largest with its money), names your sources as Data sources does, and suggests next steps from the answer itself instead of repeating your question.
- "Ask Othor AI" shows at once that the panel is opening, and a second click while it opens no longer starts it again.
- Look back on a number that is one figure per another, such as gross margin per metre, now gives each year's value the way the number is defined: the year's margin over the year's metres. Before, it added up the monthly values, so a year read many times too high (₹1,031.6 a metre on the demo company, where the definition gives tens of rupees). Its breakdown, for example by plant, now shows each plant's value in each year side by side in rupees per metre, instead of a "how the total moved" chart in ₹ crore that had nothing to show. Reports made before keep the figures they were made with.
- Opening Big Picture twice quickly no longer shows "Couldn't save": the second opening shows the report the first one wrote.
- The details behind a Sweep finding now describe the checks as they are run: a change is too old to count once it is older than 13 weeks (the details said 26), and a relationship that broke is tested with Chow's predictive-failure test. Findings from earlier nights keep the details they were made with.

## [0.43.2] - 2026-12-01

### Fixed
- Ask Othor AI no longer repeats the same lookup over and over; it answers with what it already has.
- A question about a week ("the week of 19 Oct") is answered for that week, and a balance's weekly figures now reach the latest night instead of stopping at an earlier week. If you ask about a week that hasn't been worked out yet, the answer says which is the latest one.
- The same table is never shown twice in one conversation, and the table shown is the one the answer's figures come from.
- Charts in the chat label each bar with its money (₹ lakh or ₹ crore); money in one column uses one style; part names are never shown as raw codes; "31–60 days's" and "with a down ₹3.51 L" read properly.
- "What should I look at first?" links to this morning's Big Picture instead of pasting it.
- Asking for a number by a breakdown it doesn't have yet (for example net revenue by region) gives the total first, says what can't be split yet, and offers the one-click change that adds it, with no unrelated table.
- A monthly goal draft says how it compares with your yearly goal and where last month stands against it.
- Asking for customers' phone numbers or emails gets a short answer saying where to find them, with a link to those customers in Sweep.
- "How do I add someone to a brief?" gets a short answer with a link to the brief's Recipients, and the chat only suggests questions it can answer.
- Older conversations no longer show a raw comparison ("Compared {'kind': …}"), "1 months", a "no finished run yet" card under real figures, or an empty card.

## [0.43.1] - 2026-12-01

### Changed
- Sweep and the Morning Brief: when two numbers that moved together have drifted apart but no single week of change can be found, the finding says they "have been drifting apart over recent weeks" instead of naming a date (the date used to move a week later every night). Once a finding is open it keeps the date it was first reported with, and "tracked … for N weeks" counts how long the two really moved together.
- The side menu no longer lists Ask Othor AI for now; it is still in the top bar, and its page works as before.
- Wording: the check for values piling up under a limit says what it does: it looks just under the limits you have set, not at round numbers.

### Fixed
- Chat: a monthly goal and a "moves with" rule are saved under the same name every time, so the same goal or rule is never added twice.
- Chat: a drafted line that already ends with a full stop no longer shows two.
- Chat: asking to count new customers from their first invoice date says how the number is counted now and that the dates are in the invoices tab.
- Chat: asking for a share built from a number that doesn't exist yet (a gross margin share from gross profit) drafts both numbers in one go, and a share is shown as a percentage.
- Morning brief PDF: an Action plan row is never split across two pages, and its heading stays with the first row.

## [0.42.2] - 2026-11-28

### Changed
- Pages: on a wide window the page sits in the middle of the space beside the menu, and the top bar lines up with it.
- Morning brief PDF: the What's ahead chart's labels fit, counts show no decimals, step charts name ₹ Cr, and the Since last week chart has a caption.
- Sweep and Big Picture: a partner or customer gone quiet is described in the business's own words; counts in step sentences are whole numbers; a step up in a good direction is never "at risk".
- Forecasts: the page reads the same goals the brief tracks.
- Wording: plural and possessive forms ("policy", "Exports’") are right.
- Security page rewritten, with the date of the latest security test.

### Fixed
- Sign-up, sign-in, invitations and join codes say so in place when the mail provider refuses an address (was a server error).

### Security
- CSV exports escape spreadsheet formulas; uploads are measured by what they unpack to; the source-host guard reads IPv4 inside IPv6 forms and refuses NAT64 addresses.
- New response headers (Permissions-Policy, Cross-Origin-Opener-Policy, X-Permitted-Cross-Domain-Policies), a tighter form-action, no Server or Server-Timing headers in production, and a minimal /healthz.
- Downloads are limited per company; invitation routes check the admin role on the server.
- The image is rebuilt on a fresh base with operating-system security updates.
- `othor admin person export|erase`, and removing a member erases their account when it was their last company; a daily clean-up deletes model request text after 90 days and expired sessions, codes, invitations and old contact requests.

## [0.42.1] - 2026-11-27

### Changed
- Morning brief: a step in one part of a number names the part ("Premium collected in the Himalayan zone stepped down…"), on the brief, the email, the PDF and Sweep; the same sentence is never said twice in the opening lines.
- Morning brief: the line under the headline names each source by its display name and says how far the data runs ("Data to 31 Jul"), never a source's key or the clock time of a re-run.
- Morning brief: good news sits in its own "Good news" group after "Needs attention", and is not counted as open.
- Sweep: a group gone quiet says "Your data has no status for…" (or the source's name), its table's gap column reads "Usual gap" in days, and its money is "over the last 12 months".
- Side menu: the Enterprise Edition's items sit in their own Enterprise group.
- Business Model document: owners shown by plain names, hours as a unit, multiples as 2.2×, a goal's name follows its target on upload, and entries one of Othor AI's people set up say "Set up for you by Othor AI".
- Missing records: a quiet spell ends on the newest day the data has, so a partly loaded end of the data is never a gap.

## [0.42.0] - 2026-11-27

### Added
- Business Model: the whole Business Model as a document, out and back in. Download it from the ⋯ menu as a PDF to read, or as Word or text to edit, every entry with a number that stays the same; edit it as you would any document and upload it back. Othor AI lists every change it found, one row each with today's value before and after, worked out by code from your records and your stored results; what code can't read is read by the model, which must quote your own words, and anything it can't make is left for the chat. One Apply makes them one Business Model version; Undo puts everything back. A document of your own (notes, a glossary) is read the same way, matched by name.
- Sweep › Smaller changes, from Sweep's ⋯ menu: the real changes the night found that no brief shows: under your money floor, with no money linked, or good news, and outside moves through a tested link that are small for you. Each has its plain lines, a small chart, Watch and Mute; one with no money linked has Othor AI's suggested money link, applied in one click. Filters: All · No money linked · Under your floor · Good news · Outside. Never a finding, so never in a brief.
- Morning brief: Share in the brief's ⋯ menu: who gets the brief and when in one panel over the brief, Send now to the people just added, Send today's only to an address that doesn't become a recipient (at most 10 a day), and Othor AI's suggested recipient. Admins only. On a phone, Download PDF is in the ⋯ menu too.

### Changed
- What's ahead: each row is its sentence and an (i) holding how sure the forecast is and how it was made, on the brief and on the read-only link; no confidence word. A weak forecast says so at the end of its sentence; the PDF and email put its test record in a small line under it.
- A finding whose money is counted per month also says the yearly figure its rank uses: "₹1.5 L / month · ₹18 L a year", on the brief, Sweep and a finding's History.
- A ratio is a share (a percent) only while it stays between 0 and 1; above that it reads as a multiple ("2.9×") on the tiles, movers, the Weekly Digest, What's ahead, Sweep and the charts (#173).
- Money under ₹100 keeps three figures ("₹3.62 a litre", not "₹4"), and a money chart whose values are all under a lakh is drawn in rupees (#171).
- Two values side by side that round to the same text get one more decimal (never "from 4.1 days to 4.1 days"); a change row never says "Today: 1% → 1%".
- Business Model: the version shown by the page title follows every change made in place (Apply, Undo, Good when, an accepted suggestion, the floor).
- Good direction from the name reads "on time" as up, a stock-out as down, cover days as unclear, and a word that says something bad happened (late, unpaid, delayed, missed) as down, so "Customers paying late" reads down (#169).
- Runs made before these changes replay as they were.

### Fixed
- Home's weather and the Weekly Digest read the same goal forecast the brief shows, and a goal line keeps the target's decimals and unit ("₹3.11 against the ₹3.10 goal") (#170).
- Weekly Digest: it counts only findings open on one of the week's nights; one closed in the week is counted as fixed or cleared, and a shared figure links to its own section's finding (#172).

## [0.41.1] - 2026-11-27

### Fixed
- A time between two dates read from a PostgreSQL source (such as days from order to dispatch) is now averaged in exact decimals. Before, its average could differ in the sixth decimal from one night to the next on the same rows, depending on the order the database read them, and a number built on it (the money at risk behind a spread) with it. Earlier runs replay as they were made.

## [0.41.0] - 2026-11-27

### Added
- Sweep: the checks that had no picture now have one. A week that came in outside the range expected for it shows its line with the range as it was stated before each week, the week marked (red the bad way, green the way the number should go, dark for a number you only watch); the finding page runs on to tonight and names a known week such as Diwali.
- Sweep: "Also found", a quiet list under the findings, closed until opened, for what the checks found that has no money at stake: one number that moves weeks before another (the two lines, the leader moved on by its lead, and how closely they follow at each gap tried), values piling up just under a limit (how many fall in each band either side of it), and an average sitting between two groups (both groups and the average marked). It never enters the brief or Home.
- External signals: an outside number that just moved shows its recent moves and the week to watch, with nothing drawn in the weeks ahead; its finding page shows the company's number with the outside number moved on by its lead, and how closely they follow at each lead from 1 to 12 weeks, with a ring where the later check agrees. The brief's Outside items and the brief email carry a small chart of the two.
- Morning brief email: a week outside its expected range is drawn as its own chart, with its range and the marked week, instead of a small line.
- Settings › AI Model: Check this model is on the usual model's row too, so the model Othor AI writes with by default can be tried in one click.

### Changed
- Sweep: a relationship that broke now measures its change as total over total (all the freight over all the metres, before and since the break), not the average of weekly ratios, so one thin week can no longer carry it. On the sample company the freight finding's change and its money are lower. Its chart now draws the same number: freight per metre each week, with the level before the break and the level since, so the gap between them is the change the words state. Runs made before this change replay as they were.
- Sweep: a finding's History shows its money as its header does ("Found · ₹1.5 L / month", "₹92.8 L at risk").
- Charts: green is used for a move the way the number should go, and nowhere else.
- Business Model: To review has Accept all suggestions at the top, accepting every row with a plain Accept in one version; Undo reopens those rows. The header sits on one row, its right edge in line with the table.

## [0.40.0] - 2026-11-27

### Added
- External signals: outside numbers are now tested every night, week by week as well as month by month (a lead of 1 to 12 weeks beside 1 to 6 months), each against only the numbers its reason names; a series added today has its first result after tonight's run, not at the month's check. A shared season (a monsoon, Diwali) and a shared trend are taken out first, so they aren't mistaken for a connection. At most 40 outside numbers are tested for a company, 200 pairs a night; what doesn't fit tonight is tested first tomorrow, and the run records it. Runs made before this change replay as they were.
- External signals: Add a signal, a search of the catalogue beside Suggested for you ("crude", "rain pune", "euro"), with results as you type; one click adds a line to the test, Not now sets it aside. Each kind of line has its own picture (market demand, production, trade, prices, calendars, rates, power, temperature), shown as a small grey icon before its name wherever an outside number is listed, the metric panel included.
- Business Model: a number's panel shows the outside numbers that move it, in one line each ("Moves first by about 3 weeks, the same way"), with how it was tested behind the (i).
- Morning brief: its outside items (at most two) are ordered by the money behind the number they move.
- Business Model: every number can say which way is good: good when it goes up, good when it goes down, best within a range (between two values in its own unit), or just watch it. Obvious numbers are set from their names (revenue and leads up; days, costs and complaints down) and a goal always wins; Othor AI suggests the rest, with its reason, as proposals to accept. A range is suggested from the number's own last 12 months.
- A move the good way is good news, with no money at risk; leaving a range puts at risk only the part outside it, and coming back inside is good news; a number you only watch shows its moves with no money attached. Tiles turn red only when a number moves the bad way. Runs made before this change replay as they were.
- Business Model: To review is the first tab ("To review · N"), with every proposal in one list: new numbers, good directions and Othor AI's decisions; the page opens on it while something waits.
- External signals: the small grey icon of an outside number also shows in the morning brief's Outside section, the read-only link, Sweep, the finding page, the Action plan, the Weekly Digest and the brief email.

## [0.39.2] - 2026-11-26

### Fixed
- The web's processes get 60 s to answer their start-up check, so a restart on a busy machine no longer keeps stopping them (#161).
- A brief no longer keeps yesterday's first item in place when a new finding, or one with more at stake, ranks above it tonight (#162).
- Every item in a brief asks the person Ask today would ask for that finding, not the first owner by name (#163).
- The line under a "Still open, day N" title no longer repeats the title (#164).
- A still-open item's better/worse and the "unchanged for" suggestion count from the same night (#165).
- These brief rules are recorded in each new run, so earlier runs replay as they were made.

## [0.39.1] - 2026-11-26

### Fixed
- A change in the direction its goal wants no longer carries money at risk: the direction is read from the goals where the Business Model keeps them (#152; changepoint v4). Older runs replay as they ran.
- A night run late, after later nights already exist, compares with the latest night dated before it, never a later one; the choice is stored in the run. This ends stale "fixed" lists, money carried from later nights and negative day counts after a backfill (#153).
- The Weekly Digest counts one run per date (the latest), so a re-run night is not counted twice and "first seen" is Sweep's own date (#154).
- A widening spread's title starts on the same date as its window and money (#155), and spreads and stock-level steps put at risk only the gap to normal, capped at half, not a plant's whole sales (#158; rising variance v3).
- Highlighted figures no longer split words or dates ("31 Mar", "TiO2") (#156); goal targets keep their paise ("₹3.10") and whole watch values drop the ".0" (#157).
- External Signals' suggested reasons read plainly ("Some of your business is in US dollars") (#159).
- The finding page works out where a finding would rank in each brief once per run, not on every load (#151).

## [0.39.0] - 2026-11-25

### Fixed
- Sweep: a lasting step in a number that isn't in rupees now puts at risk only the part of its linked rupees that the size of the step says, never all of them (#138). A share moves in points of the whole (scans away from the dealer's district 3.2% → 3.8% puts 0.6% of primary sales at risk, about ₹29 L of ₹48 Cr, not ₹48 Cr); a count, a duration or another number by how far it moved from where it was (orders 1,000 → 800 a week: 20%). It is never more than half the linked rupees. A step from nothing (a number that was 0) is still reported and says its money can't be sized; a step the way the number's goal wants puts no money at risk. The finding's "How is this calculated?" shows the linked rupees, the share and the limit. A small step can now fall under your floor for problems worth reporting. Earlier runs keep their figures.
- Replay: runs made before the Sweep changes of 24 and 25 Nov (the spread's start week, rupees at risk for a non-rupee step) and before the company's size was recorded replay byte for byte again; each run now records the versions of these checks it ran. The finding's "How is this calculated?" names the version of the check that made it.
- Sweep: a finding no longer closes just because more checks ran that night (#142). Adding breakdowns raises the number of checks, which raises the bar every finding must clear, so findings whose numbers hadn't changed closed overnight as "Cleared by data". Now a finding opens at the usual bar and, once open, stays open while it stays under a looser one (0.05 instead of 0.01); a new finding still needs the usual bar. One that does fall under it says so ("Below the bar: more checks ran, its numbers held", or "Weaker: below the bar to stay open"), and How is this calculated? shows both bars and how many checks ran. Nights before this change replay as they were.
- Goals: a goal in days keeps its own decimals: "at most 3.5 days" reads 3.5 d, and where it is heading 3.6 d, never "4 d" (#147).
- Goals: a goal on a count reads in whole numbers everywhere (the brief, Home, the Business Model, Forecasts and Discover): 2,27,200 target, heading for 2,09,773, never "2,27,200.0" (#148).
- Business Model: the Decided by Othor AI list names each record plainly ("Goal: First-year premium each month", "Number: Banca share"), never by its key (#149).
- Signed-in Home no longer fails on an install made from the image alone: PyYAML, which the numbers-for-your-size catalogue reads, is now a runtime dependency (it was only in the development set). CI now imports every shipped module with the production dependencies alone.

### Changed
- Pages stay fast with many companies signed in at once: each night's numbers are also kept in a small page index beside the run, so Sweep, a finding, the Business Model and Edit brief open a run that isn't in memory in milliseconds instead of rebuilding it (Sweep about 450 ms → 20 ms on the sample company). A run from before this release builds its index once, on its first page. The index is a cache: it is not part of the run's ledger or replay, and deleting it is harmless.
- othor.ai's web now runs as two processes, so one slow page no longer holds up the others. `othor web` can run several processes on one port: `--workers N` or `OTHOR_WEB_WORKERS` (default 1; othor.ai runs 2). The scheduler still runs only in `othor worker`.

## [0.38.0] - 2026-11-25

### Added
- External Signals (Enterprise Edition) has many more public series to test against your numbers: about 320 in all, up from 87. Suggested for you draws on them, each with one plain reason, and the chat adds one by name (“add rainfall in Mumbai”) to the nightly test; only links that pass the test are reported. The new kinds, each with its source credited:
  - the rupee against 29 currencies (up from 16), worked out from the European Central Bank's reference rates (free reuse with the source quoted), and the ECB's key interest rates (deposit facility, main refinancing);
  - overnight and 10-year government bond rates of large markets, from the OECD (CC BY 4.0), each named for what it is: "US overnight interbank rate (follows the Fed's policy rate)", never a policy rate; the RBI's repo rate as before;
  - 67 commodity prices (up from 25) from the World Bank's Pink Sheet (CC BY 4.0): crude oil, gas, coal, metals, fertilisers, grains, oils, sugar, cotton, rubber and more;
  - demand in export markets: retail sales, factory output, construction and producer prices in the EU and its member states (Eurostat, CC BY 4.0), retail sales, factory output and lead indicators of major markets (OECD, CC BY 4.0), and imports, industrial production and retail sales of markets in South and South-East Asia, the Gulf, Latin America and Africa (World Bank Global Economic Monitor, CC BY 4.0);
  - India's consumer prices, industrial production, exports, imports and share prices (OECD, CC BY 4.0);
  - electricity demand and generation, India's by source and large markets' demand (Ember, CC BY 4.0);
  - rainfall and temperature in 18 large Indian cities, beside the states' (NASA POWER, a model estimate; no restrictions on use, credit NASA LaRC POWER);
  - India's public holidays: working days in each month from the gazetted holidays for 2023 to 2027 (Department of Personnel and Training, built in, no download).
- Each public series is downloaded once for the whole install and shared by its companies; daily values older than five years are kept as the month's average.
- When a source can't be reached, External Signals says which month its stored values reach, and the test goes on with them.
- An install without internet access can take the same values from a file: `othor signals export <folder>` on a connected install, `othor signals import <folder>` on the other, with every file's checksum checked before anything is stored.
- data.gov.in can be read with the install's own free key (`OTHOR_DATA_GOV_IN_KEY`); no series uses it yet.
- othor.ai/learn/checks: a small picture for each check.

### Changed
- Settings: the tab where you choose the model is now called AI Model.

## [0.37.0] - 2026-11-25

### Added
- Any model: Settings › Othor AI lets the super admin or an admin choose the model Othor AI writes with. Pick a provider (Claude, OpenAI, Gemini, Azure OpenAI, Mistral, DeepSeek, Groq, Together AI, OpenRouter, Ollama on your own machine, or another model server such as LM Studio, vLLM or llama.cpp) and a model, for every kind of work at once or one kind at a time. Paste the company's own key: it is kept encrypted, shown afterwards only as "Key saved", and never logged or exported. Check this model asks it one question on made-up figures and scores the answer in place; Back to the usual model undoes the choice. Every change and check is in the Audit log.
- Work done on the company's own key or model server is outside the monthly AI allowance; it is still listed on AI usage.
- Chat answers and brief rewrites: the model now writes each figure as a placeholder and Othor AI puts the computed number in, so a right number can no longer appear under the wrong label ("3 were suppressed" when 3 were clean). A sentence with a number of its own is dropped, and each Action plan line may use only its own figures (#122).
- Each company's browser tab shows its own icon: its logo, or the first two letters of its name. When a logo won't read at tab size, Settings › Company › Logo suggests the letters, and the owner applies them.
- Suggested numbers for the company's size and goals (#76): from the last 12 months' net revenue Othor AI places the company in a size band and suggests the numbers companies of that size usually watch, the ones serving an off-track goal first, each with its figure and one plain reason. They show in the Business Model's To review, on Home's Suggested by Othor AI (with Not now and Undo) and under the checklist item they complete. Accept adds the number; one that needs another source offers Connect a source.
- Action plan and briefs link to each other (#110): Home's Action plan card names the briefs its lines come from, each line opens its own brief's Action plan, and a brief's Action plan leads back to today's plan across your briefs.
- Next 4 weeks opens Forecasts (#109): a week on Home opens that week on Forecasts, and the brief's What's ahead links each number to its chart.
- `make demo` ends with a one-time sign-in link (development only, 15 minutes, used once), and the demo company is in US dollars and New York time by default (`CURRENCY=INR` for rupees and India time).
- The README opens with a 30-second tour of the real app.
- othor.ai/demo: two new videos, People and Audit log.

### Fixed
- Sweep: a widening spread now says the week it really widened ("Dispatch time spread at Coimbatore tripled from 14 Sep"). Before, it always said the first week the check looks at (8 weeks before the night), so the date slid a week every week and could fall before the spread began; the rupees at risk run from the real start.
- A sentence from Othor AI that says a number moved the wrong way, or miscounts what ran, is dropped (chat) or keeps the template's words (brief) (#120).
- A number drafted from an uploaded workbook now finds its tab when the same workbook is connected as Google Sheets, instead of staying "No source" (#116).
- Times on partly refreshed parts of a page (People's Last signed in, Home's Updated line) use the company's own time zone (#125).
- People's suggestion to invite someone names each area in plain words, not its internal key (#126).
- README and CONTRIBUTING: on Windows, `make demo` needs a WSL 2 terminal (#127). `make seed` follows the sample databases' port settings, and `make dev` and `othor demo` print the ports in use.

## [0.36.0] - 2026-11-25

### Added
- External Signals: Othor AI suggests the outside numbers worth testing for your business, from the Business Model, each with one plain reason and the numbers it could lead: "Suggested for you" with Add to the test and Not now, a card on Home, and "what outside things affect my business?" in the chat. A catalogue of 87 public series (World Bank Pink Sheet commodities, ECB exchange rates, NASA POWER rainfall and temperature by state, the RBI repo rate), each with its licence and credit; only links that pass the test are reported. A new satellite-dish icon for External Signals.
- Settings › Company: rename the company in place; the web address stays the same; recorded in the Audit log.
- Blog: a post's pictures open full size on a click.

### Fixed
- The numbers check reads a date written "1 Nov 2026" against the 2026-11-01 it came from, so correct chat answers are no longer dropped (#123).
- The chat no longer takes the text "null" as a tool name (#119).
- The brief's (i) says how many sentences Othor AI reworded, instead of "rewritten" when nothing changed (#124).
- The company address is lowercased as you type (#115).
- The Audit log names the person removed from People.
- Names like TiO2, DSO and GST keep their capitals inside sentences.
- Look back's Read again reads today's years, not the old report's (#121).
- The website's editions table: the Audit log and its CSV are in every edition.

## [0.35.3] - 2026-11-25

### Fixed
- The numbers check on every model answer now reads numbers written as words: "Fourteen customers" is checked as 14, "twenty-one" as 21, "three hundred" as 300, so a number a model spells out can no longer reach a brief or the chat unless it was computed (#118). A lone "one" stays a word.

## [0.35.2] - 2026-11-25

### Changed
- Look back on young data: with fewer than two complete financial years, a report compares the latest complete months with the same months a year earlier (e.g. Jul–Oct 2025 against Jul–Oct 2026) instead of saying it can't tell. A connected read reaches the last full month when the older year is empty; reports made before keep their numbers; the budget still needs whole years.
- Discover: every group's dashboard, not only Collections, shows its numbers' parts on one scale, a weekday heatmap for a number kept by day, a sortable table by the first split (against the month before and the same month last year), and "By …" chips.

## [0.35.1] - 2026-11-24

### Fixed
- Google Sheets: a sheet whose dates are stored as text no longer fails its nightly read ("Cannot compare values of type VARCHAR and type DATE"); the date is converted in the window as it already was in the period.

## [0.35.0] - 2026-11-24

### Added
- Audit log: a page in the side menu (Setup, after AI usage) for the super admin and admins. Who did what, and when, newest first, in plain sentences: a person, Othor AI acting on someone's request ("Othor AI (asked by …)"), System or Othor support. The object is linked to its screen; a row with a before and after opens its details in place. Filters by who, kind and time, "Load more" in pages of 50, and Download CSV of the filtered rows. Othor AI's own drafting shows as "Othor AI wrote: …" with the task and its result, never the text.
- Othor AI chat: a read-only tool answers "who changed … last week?" from the same log.

### Changed
- Events now name the person by their user id where some actions wrote their email address; older rows still read as the person. A change Othor AI applies on someone's request is recorded as Othor AI acting for that person, and applying a draft Othor AI wrote says so.
- The export's `events.csv` gains plain "who" and "what" columns, worded as the Audit log shows them.

## [0.34.1] - 2026-11-24

### Changed
- Sweep: a lasting step in a number that isn't in rupees (truck fill, stock in kilograms, a count) now carries the rupees it puts at risk, through the number named as what it puts at risk (the same link the spread check uses), shown as "at risk". Before, such steps had no money and fell under the money floor. A number with no such link is unchanged.
- Business Model: a customer-like breakdown can say what one is called and what it does (for example partner banks that issue policies), so "still marked active but gone quiet" findings and their Action plan lines read in the business's own words. Without them, nothing changes.

## [0.34.0] - 2026-11-24

### Added
- People (Enterprise Edition): invite admins by email from Settings › People, with Resend, Revoke and Remove; the invitation's link opens a join page and a 6-digit code signs the person in. Othor AI suggests brief recipients who aren't in yet.

### Changed
- The person who set up the company is shown as the Super admin. Only the super admin can close the company, change the licence, export everything or remove people.
- The "Drafts only" note is no longer shown on any screen. Nothing Othor AI drafts changes anything until someone applies it, as before.

### Fixed
- Sign-in: after entering the code, the email step no longer shows again when the code form was sent twice (a paste or autofill, then Continue or Enter); it was most visible in Firefox.

## [0.33.13] - 2026-11-24

### Changed
- Morning Brief: a quiet night's title gives the count and how long ("Nothing new came up; 3 items from last week are still open, the largest for 12 days."); the items are listed below it.
- Action plan: a watch's name reads as a phrase ("dispatch time spread for Coimbatore", "the share of receivables over 60 days") and the limit as "above your limit of 1.6 days".
- Data sources: the table's cells stay on one line, and Tables, Schemas and Manage line up down the rows.

### Fixed
- Google Sheets: choosing a spreadsheet works in Edge and Firefox too ("The API developer key is invalid" before).
- Morning Brief: the sentences under the title no longer say the top item twice when the title leads with another one.
- Sweep: a widening spread still open keeps the start it was first reported with ("doubled from 17 Aug"), instead of a start that moved a week later every week.

## [0.33.12] - 2026-11-24

### Added
- `make demo`: one command from a fresh clone to a working sample company. It starts the app and its databases, loads Indigo Thread Co. into the sample MySQL and PostgreSQL, sets the company up as an owner would (sources connected read-only, Business Model confirmed), runs the night of 1 November 2026 and prints where to sign in. The README's "See it in 5 minutes" describes it.

## [0.33.11] - 2026-11-24

### Added
- Website: a long read, "Significant is not material": why a result that is unlikely to be chance can still be too small to act on, and how Othor AI's money floor keeps those out of the brief (the sample company's 1 November night, from 363 results to 8 findings).

## [0.33.10] - 2026-11-24

### Added
- Website: two posts, "Is this drop real, or just April?" (how a month is judged against its own time of year and the known patterns the owner has named) and "What the Morning Brief does between 2 and 6 AM" (one night, step by step).

### Fixed
- Data sources: a source with no rows on its usual quiet day (a sales warehouse on Sundays, a weekly sheet) reads Up to date instead of warning "Not updated since"; a gap on a usual day still warns.
- Local development: `make dev` finishes; the worker and the stylesheet watcher no longer run the web health check they can't pass.

### Fixed
- Data sources and Home: a source with no rows yesterday on a day it is usually quiet (a sales warehouse on Sundays, a sheet updated weekly) shows "Up to date" with its newest date, not a "Not updated since" warning. A gap on a usual day still warns.

## [0.33.9] - 2026-11-23

### Added
- Website: the other 24 posts from the old blog on othor.ai/history, revised and sourced: History of BI (Hollerith, Enigma, SABRE, Moneyball, Walmart, Netflix, Cambridge Analytica, ChatGPT and more), decision intelligence (von Neumann, the Berlin Airlift, Nash, Koopmans, Simon, decision support systems, interior-point methods and more) and COVID-19 dashboards. Every old blog.othor.ai address redirects to its own post. The history page has finer eras and compact rows.
- Website: links to othor.ai/compare from the home page's "A new BI" section and from /enterprise.
- Website: the 30 data visualizations post gains pictures for the parts that had none: public-domain and openly licensed originals with their credits, and charts drawn by Othor AI from public data, each saying so under it; Rosling's TED talk and NASA's Climate Spiral as videos that load only when played, and the Met Office's post on X quoted with its link.

### Changed
- Business Model: To review's Accept and Suggest edits at the row size. External Signals' review rows: Accept and Decline at the same size; Suggest edits removed there.
- Website: the blog's three history tracks are one "History" chip to othor.ai/history, and the chips wrap instead of breaking their words.
- Website: the blog posts list only the founder as their author; the technical paper's byline follows.
- Website: Learn › Home describes Home as it is now; proposals are on the Business Model page and questions in the Othor AI chat.

### Fixed
- Website: the open-source page and the Enterprise comparison no longer put Forecasts in both editions. The open core forecasts in every brief (What’s ahead); the Forecasts page is the Enterprise Edition’s. The comparison also lists the Weekly Digest.

## [0.33.8] - 2026-11-23

### Added
- Website: othor.ai/history, the history of intelligence: business intelligence, decision intelligence and data visualization on one timeline, by the year each story happened. Five posts from the old blog, revised and sourced: the Target pregnancy prediction, 30 data visualizations that changed the world, Kantorovich and linear programming, Bellman's principle of optimality, and Karmarkar's algorithm.
- Old blog.othor.ai addresses redirect permanently (301) to the new posts, the history page or the blog.

### Changed
- Business Model: To review at the top, with the proposals that were on Home, each with Accept and Suggest edits (which opens the chat on it); then tabs Business & Goals, Numbers, Names & Patterns and the level, its checklist open. The "to review on Home" button went.
- External Signals' proposals: Accept and Suggest edits.

### Fixed
- The same goal entered twice made two "at risk" proposals; it is now one, and a decision or Undo covers both.

## [0.33.7] - 2026-11-23

### Added
- Website: othor.ai/compare and a page for each of five other ways to know your numbers (BI with an AI copilot, chat AI on your data, AI-native analytics tools, automated insights and anomaly alerts, the analyst and spreadsheet way), each beside Othor AI: what it does well, where it stops, a side-by-side table, an example from the sample company's brief and a screenshot. Compared as of November 2026 from each vendor's public documentation, with a trademark line. Compare is in the Product menu and the footer.

## [0.33.6] - 2026-11-23

### Changed
- Home: Today's action plan sits below the briefs, above Suggested by Othor AI.
- Briefs: the Action plan comes last, just above Since last week, on the page, the read-only link, the emails and the PDF.
- The ⋯ menu at the top right on more pages: Sweep's History, and the Morning Brief list's Archive and Weekly Digest. On phones every ⋯ menu opens inside the screen.
- Tab bars wider than the page scroll sideways (mouse wheel or swipe), with a fade on the side that has more.
- The sub-processor register says Business Model, not Ontology, and lists Anthropic (Claude Code), which our engineers use to build and run the service.

### Fixed
- A number that reads a table set to ignored no longer stops the company's whole nightly run: that number is left out and shown as needing a source, with the reason. Setting a table to ignored now names the numbers that pause.

## [0.33.5] - 2026-11-22

### Added
- Website: an Action plan video on othor.ai/demo, right after Setup (54 s, the same voice and captions as the others).

## [0.33.4] - 2026-11-22

### Changed
- The Action plan's icon in the side menu is a flag (owner, 22 Nov 2026; was a tick).

## [0.33.3] - 2026-11-22

### Fixed
- External Signals: one genuine link among many candidates can now be suggested. The link test's
  p-value floor was 1/500 (499 permutations), so after the false-discovery pool over a company's
  candidate pairs (22 for the sample company) a single real link could never reach q ≤ 0.01. It
  now draws 9,999 seeded permutations, computed at once on ranks (same statistic, lags, held-out
  check and pool). Look back reports made before keep their method and replay byte for byte.

## [0.33.2] - 2026-11-22

### Changed
- What to do is now **Action plan** (owner, 22 Nov 2026): the side menu, the page at
  `/action-plan` (`/what-to-do` redirects, and links and holds made from it still return there),
  Home's "Today's action plan" card, and the section at the end of every brief, its emails and
  its PDF; Sweep says a hold was made "from the action plan".

### Added
- Action plan: Recently resolved, the last 30 days at the foot of the page. Each step that ended
  says how long it was open, when, and why: the numbers no longer show it, back on track, back
  inside its limit, explained by your answer; a step you muted or snoozed says so ("Muted 31 Oct").
  Home's card says how many resolved this week. Computed from the stored briefs; nothing new to tick.
- Website: the Action plan on Pricing (Free card), Product, Home, How it works, Learn (The Morning
  Brief) and llm-info.

## [0.33.1] - 2026-11-22

### Changed
- What to do: Watch opens in place, as a side panel, from a brief, Home and the What to do page
  (`?panel=watch`); Close and Start watching stay on that page. Brief cards have Watch beside
  Snooze and Mute, or "Watching · alert above …" once watched.
- What to do: figures in action sentences are bold; the person to ask is named once; the chosen
  brief tab is kept after a snooze, a mute or a panel; the dot before a brief chip is centred.
- Look back: value per customer names the group's size beside the best ("a median of ₹77.7 L
  across 11 customers"); a group under 5 customers is never called best, and reads "too few to
  call" on the card and its chart; a new groups table (Customers, median per customer); the same
  floor for "deductions rose the most".
- Contact us (website and the app's panel): no topic is chosen by default; the headline reads
  "How can we help?" until one is; links that name a topic open on it as before.
- othor.ai/demo: the External Signals video re-recorded so every scene matches its narration
  (the brief's Outside item, the External signals page with fetch times and a connection, Check
  now pressed, Home's suggestion); the invented sample company's links are staged for the
  video, the public figures are real.

### Fixed
- What to do: an action from a watch past its limit comes only from the brief's own numbers (a
  Dispatch brief no longer offers receivables or customer watches); a watch that follows one of
  the brief's findings folds into that finding's action.
- What to do: the watch sentence never reads "12%, above its 12% limit" (decimals are added
  until value and limit differ), the number's name is lower case mid-sentence, money and days
  in their units.
- What to do: a quiet brief offers at most one action from the largest finding still open for a
  week ("Still open · N days").
- What to do: plainer template sentences per check (no "call them", no capital after a colon,
  the item's title not repeated).
- Briefs: a headline number that misses its band by less than the rounding reads "in band",
  never "−0% vs band"; "close in 1 day" and "close today".
- Sweep and briefs: a step change's note reads "it has held since the week of …" (the date was
  missing). Replays of runs sealed before 0.33.1 show this one line differing.
- Look back: a report made from a Suggested Look back no longer fails with "The confirmed
  numbers have no night run to read from yet." (it was never given its years); each cause now
  has its own message.

## [0.33.0] - 2026-11-22

### Added
- What to do (#110): every brief ends with up to three actions (page, read-only views, both
  emails, PDF), picked by code from the brief's items, an off-track goal and breached watches,
  stored in the issue body (replay reproduces them); related findings fold into one action;
  template sentences per check, goal and watch; Othor AI's wording (`brief_rewrite` v2) is kept
  only where its figures match the template's.
- Home's "What to do today" card and a What to do page (side menu, after Home): every action
  across today's briefs once, tabs per brief in place, Start here · Also today · Nothing to do,
  and "N snoozed or muted · See them in Sweep →".
- Snooze, Mute and Watch on What to do rows and brief cards; `also=` holds every finding of a
  folded action at once; `back` returns to a brief, What to do or Home; a finding already
  watched (matched by the number watched, not only the finding) shows "Watching · …".
  Watch from these pages opens Sweep's Watch panel, which returns to where it was opened.
- Home's Next 4 weeks cards open the Forecasts page when it is licensed (#109).
- Blog: "The German tank problem", "Why Othor AI says what it can't tell you" and the long read
  "The most dangerous equation".

### Changed
- The finding panel: tabs Finding · How it's calculated · The number · Query · Run; one footer
  row (run line with its details behind an (i), Watch · Snooze · Mute as quiet buttons, Add to a
  brief as the one primary); one button per other tab.
- Sweep's Suppressed tab: a plain line per section; held findings with their date, where they
  were held (from 0.33) and Undo, snoozed first; known patterns with their finding count;
  proposals with "Review on Home"; Show all after five. Watching reads Above / Below / Inside
  the limit. Suppression proposals name what recurred ("the same dip"), not the check.
- A finding's question to ask comes from the brief's rule, so the panel and the brief agree.
- Website: the demo page's video frame (1px) and the Hosted pricing card (2px) take the Ask
  Othor AI gradient border.

### Fixed
- Watch this: the limit shows in money or days ("₹64 L", "2.4 days", not "6.4E+6") and is read
  back as typed; its chart uses the number's units with readable axis labels; plain words, plain
  owner hints.

## [0.32.2] - 2026-11-21

### Added
- Website: othor.ai/demo, a page of its own like an app: the intro tour and one short video per
  feature (Morning Brief, Sweep, Business Model, External Signals, Setup, Discover, Forecasts,
  Look back, Summary, Weekly Digest), recorded on the invented sample company with a voice-over
  and captions; the home page's second button reads "Watch Demo Videos".
- Website: the top menu has Security under Product, and Contact after Pricing.

## [0.32.1] - 2026-11-22

### Changed
- Every side-menu page opens with one plain line under its title; the grey second line moved
  behind the title's ⓘ where it held detail (#108).
- Settings in tabs: Company, MCP, Charts, Delivery, Your data, Licence; one at a time, switched in
  place, the tab kept in the address (`?tab=`).
- The materiality floor ("Problems worth reporting · over ₹5 L") moved from Settings to the
  Business Model, edited in place as money ("₹5 L", "5 lakh", "500000"); the same `materiality`
  record, so the night's spec is unchanged in kind; event `ontology.floor_changed`.
- Business Model's level bar lights one tick per checklist item done.
- Discover: Switch on's Undo sits in the computing box; the "is on" note comes once, with the
  dashboard.
- AI usage: token counts in short (256k of 500k); the table keeps exact counts.
- /contact opens with only the top bar, then the form.

### Fixed
- Discover: a group switched on with history draws its headline numbers and trend from the run's
  stored values at once; its write-up describes that movement (prompt `discover_summary@v2`) and
  writes each number's name as given.
- Money: a goal's range keeps three figures ($541–592M, not $540.8–592.3M).
- The live demo stream: costs follow the weeks the plants move, so margin per metre holds on every
  night.

## [0.32.0] - 2026-11-21

### Added
- Summary 1.1: a dark summary card at the top (the period's lead change, numbers that moved
  together and which leads which, from Sweep's stored pair and lead/lag results, the week a line
  shifted, and look-alike numbers with a one-click merge draft in the Business Model). Lines mark
  their high and low with values and hover values; a tiny starting value reads "from X to Y"
  instead of a huge %; rebounds and big jumps worded honestly; "No data yet" rows fold into one
  line. Template words without a model; every figure inserted by code.
- Business Model 2.4, the levels: the level card and checklist on the Business Model page (Must
  have, Good to have, Full potential), each missing item with what it unlocks and its sentence
  pre-filled in the chat; drafts found in the files and sources, each one Apply; onboarding ends on
  the level card; the sample company's complete Business Model as an example PDF.
- Chat 1.3: setup decisions open with Othor AI's suggested answer and why, with Apply and Suggest
  edits; no pick without a model. A definition that needs a new number (net revenue less rebates
  from a ledger account) proposes the number and the formula together, one Apply.

### Changed
- Morning Brief 2.4: a day with no finding says so plainly, then the ordinary picture from the
  brief's numbers (against the week or month before, the usual range, the largest and smallest
  part, goal progress), never worded as a finding; a quiet day with items still open says how many.
  On the page, the card, the PDF and the email.
- Weekly Digest 1.1: every issue carries stories from the ordinary numbers, busy week or quiet.
- Money: one rule everywhere (brief, goal lines, Sweep, email, PDF): three significant figures,
  the unit by size, no trailing zeros (₹9.8 L, ₹60,000, $46.2M), a range's ends in one unit.
- Pricing: each plan says who it is for; Hosted lists its modules one by one with their icons,
  the Free card the open core's; On-premise starts from Everything in Hosted, with custom AI
  models; the Hosted button reads "14-day trial".
- Privacy policy: the contributor licence agreement line (CLA Assistant records the GitHub
  username and signing time).

## [0.31.0] - 2026-11-21

### Added
- Forecasts (Enterprise Edition): a page of its own after Summary. What's ahead in plain words,
  each goal's chance of being met with its range, the next 4 weeks, any number's line with where
  it stops being safe to plan on (the company's existing ±35% setting), every number's next
  period, range, how far ahead it can be called and its track record, and what the forecasts
  assume. The nightly forecast step now stores each number 12 periods ahead (`horizon` in the
  run's forecasts.json) from the same fit, so every other reader keeps its numbers. Othor AI words
  the band and goal lines once per run after the run seals (prompt `forecasts@v1`, every figure
  checked); templates otherwise. The chosen window stays in the address. Licence feature
  `forecasts`.
- The line chart's `horizon` annotation ("can see to here", the range past it lighter).
- /llms.txt and /llm-info are live.

### Changed
- One forecast for every goal: the brief's tiles, goal lines, What's ahead, Discover and Forecasts
  read the v2 forecast, and one rule labels a goal (80% or more on track, 20% or less off track,
  at risk between).
- Sweep's checks as squares, always 12; External Signals' check ("Ext") is the 12th, grey where
  it isn't on.
- Since last week: "Also still open" for the open items not in today's brief; its chart from 5
  nights.
- Home: a brief whose top item already leads another card shows its own next item.

## [0.30.2] - 2026-11-21

### Changed
- Sweep: the checks are a block of squares, four across, with each check's short name, instead of
  the ring; always 12, External Signals' Outside last (grey where it isn't on, with how to turn it
  on). The card reads "Checks · 10 / 12".
- Number cards are back in light bordered cards with plain labels on Sweep, AI usage, the Archive
  and Big Picture.

### Fixed
- Home: after Run again now, a brief whose rerun made no issue shows that day's 06:00 issue instead
  of "No issue yet".

## [0.30.1] - 2026-11-21

### Changed
- Plain Facts is named **Weekly Digest** on screen, in the email subject and the PDF, and has its
  own side-menu item below Discover (Enterprise Edition); its pages move to `/weekly-digest`. The
  Home button is gone; Morning Brief's link and the Settings › Delivery switch stay.

### Fixed
- The licence signer now accepts `plain_facts`, so a licence can name the Weekly Digest; a test
  checks that every enterprise feature can be signed.

## [0.30.0] - 2026-11-20

### Added
- Plain Facts (Enterprise Edition): the week's business as a newspaper's data page, every Monday
  at the brief time, by email with the same page attached as a PDF, and in the app with an archive.
  Code picks the theme (a goal at risk, or the biggest move it can explain) and builds 3 to 5
  sections with a chart each, big-number callouts and the round-up (what Sweep found, what reached
  a brief, goals at risk, what's ahead). Othor AI writes the words in one call per issue, every
  figure checked; without a model the issue goes out in template words. On for every licensed
  company; Settings › Delivery switches it off. New tables `plain_facts_issue` and
  `plain_facts_choice` (migration `e0009_plain_facts`), in the export.
- Setup: the "Drafting from your files" box shows how long it has been working, and a calm note
  past 90 seconds.

### Removed
- The weekly digest email: Plain Facts carries its counts and lists in the round-up.

## [0.29.4] - 2026-11-20

### Added
- A new brief shows its first issue at once, made from last night's results ("From last night's
  results · first scheduled issue tomorrow"); nothing is emailed until Send now. The night's own
  issues and replay are unchanged.
- Switching on a Discover group computes its numbers right away: the group page says "Computing
  your collection · about a minute" and fills in without a reload; Try again if the run fails.
- Home: "Suggested by Othor AI", up to three cards from Discover and Look back, each with Review
  or Make this report and Not now; the rest a link away.

### Changed
- Switch on opens the group's page (from Discover or Home); what was just done shows in the dark
  toast with an outlined Undo.

## [0.29.3] - 2026-11-20

### Changed
- Look back (Enterprise Edition): a made report reads like a Discover group's page: the answer
  first in one band (look at next, biggest driver, what it means), headline numbers, a card per
  section with its chart, what Othor AI would have caught, a sortable table of the biggest moves
  behind the change, and how it was made. Reading, planned, running and failed share the same
  header; the PDF and the email follow the new order. Nothing new is computed and no new model
  call is made: the page shows what the report already holds.
- The green-to-cyan button is now for Big Picture only: Look back's Make this report and Make
  the plan, and Discover's Switch on, are the blue button; New brief's Add goal is the soft blue
  one; Ask about this group is the quiet outlined button, like the top bar's Ask Othor AI.

## [0.29.2] - 2026-11-20

### Changed
- A brief with picked numbers shows items on its own numbers first; findings on the numbers
  they're directly computed from fill the places left. Leadership (the default brief) still sees
  the whole company. A focused brief with nothing tonight says "Nothing new on {brief} ·
  {default} has n items".
- New brief picks only the numbers that answer the question (no padding to six), names what no
  number measures yet ("Not watched yet: dispatch time · Find it in Discover"), and offers a
  target you stated ("keep DSO under 45 days") as a draft goal in one click; the goal's figure
  comes from your own words. Prompt `brief_draft` v4.

## [0.29.1] - 2026-11-20

### Changed
- Toasts are a dark bar with white words, so they're noticed over the light top bar; every action
  in a toast (Undo, Retry, Refresh everything) is a small outlined button, never underlined text.
- The ⋯ menu at the top right: room around and between its rows, a hover background on each row,
  and a clearer shadow.

### Fixed
- After Create brief (and any other action done in place), the toast now leaves on its own and
  doesn't come back on Back: the page's `?created=` leaves the address.

## [0.29.0] - 2026-11-20

### Added
- Discover (Enterprise Edition): a switched-on group's page is a dashboard: headline numbers,
  the trend with what's ahead, where the change is, how the amount owed moved over the month,
  overdue by age, when money comes in, the parts on one scale, the goal, what Sweep found with
  the group's own cross-check, a sortable customer table and how it was made. Chips (window,
  split, compare with last year) change it in place.
- "What's happening here": a short write-up by Othor AI, made on the first open after a night
  and by Write summary / Rewrite; it sees the names of the numbers and their breakdowns with
  their totals, never rows; every figure in it is checked. Without a model, the same band from
  the computed results.
- Ask about this group: the Othor AI chat about one group.
- Collections drafts more: amount owed, over 60 days, customers paying late, new invoices,
  collected, credit notes and bank credits, split by customer, region and days past due, with
  the check "Bank credits match collections". Switched on in one Business Model version.
- Chart kits 1.0: shares stacked to 100%, a weekday heatmap, a goal bullet, small multiples, and
  a line whose forecast range reaches past the last actual.
- Breakdowns can be computed (an age band from the due date and the run's date); compiler m29.1.
- A new table, `discover_summary` (migration `e0008_discover_summary`), included in exports.

- Discover: Remove a group from its ⋯ menu. A group that's on is turned off in one Business Model
  version; it then leaves Discover and, if its tables still hold it, is offered again under
  Suggested with today's numbers (a group switched on before 0.29 gets the new dashboard this way).

### Changed
- DSO shows as "Days to get paid" on the dashboard, with "DSO" behind its (i).

### Fixed
- Every (i) opens in normal case, never in the capitals of the label beside it.

## [0.28.5] - 2026-11-20

### Added
- Morning Brief: "Since last week" at the foot of every brief (page, PDF, and a short version in
  the email): what was reported, what was fixed and how (back to normal, a known pattern, set
  aside), what's still open and for how long, better or worse, a chart of open items with each
  fix marked, and at most one suggestion (snooze a long-open item). All from stored nights: no
  model, no source read; replayed byte for byte.
- Sweep: the detectors as the first of four cards, a ring with each detector's line behind it.

### Changed
- Emails in the calm style: no card frame, section titles in caps, hairlines instead of boxes,
  one solid button.
- Toasts: quieter, over the top bar while they show, the action as quiet text; they leave on
  their own (6 s, 12 s with Undo). "Run again now" reads "Refresh everything".
- New brief: the question box as the chat's, suggestions with where each came from, no preview of
  tomorrow's brief, Change anything on one line.
- The brief's subject says how long an item has been open ("Still open, day 9 · …").
- Enterprise: External signals has its own page (To review, Connected, Watching for connections).

### Fixed
- A brief created today opens before its first issue and says when the first one arrives.
- An item that changed recently no longer leaves the brief's top items early.
- Enterprise: the External signals check no longer stops on a month with no value, and a stopped
  check says so and can be asked again.

## [0.28.4] - 2026-11-19

### Changed
- Morning Brief: the brief's name with an (i) that opens a short list (run, sources, how items
  are ordered, what changed since yesterday), the day and time under it; Question to ask today
  only at the foot, naming whom to ask even before a team is set up; one heading style; Snooze
  and Mute as icons that say what they do; the two item cards line up side by side.
- An item unchanged for a week steps out of the brief's top items into a "Still open" list; it
  comes back the night it changes. The opening paragraph names each item by its own title.
- Brief wording: one customer reads singular; the slowest tenth says up, down or about the same;
  forecast misses in the number's own unit and plain words; ranges written one way; metres whole.
- Summary in the calm style: quiet controls, theme-blue lines, the change on the right; money
  charts under ₹1 Cr drawn in ₹ lakh. Simple / Full detail uses the same switch.
- Ask Othor AI: answers as formatted text with a plain table; opens at its latest answer; each
  reply dated; a word that fits several numbers lists them; dates read "18 Nov 2026".
- Sweep: one History button; History shows the last 10 nights and more in place.
- Home: no Recently accepted list.

### Added
- Outside signals (Enterprise Edition): Turn off / Turn on per signal, and Check for links now.

### Fixed
- Suggest a goal says when a number's history is too short and reads the number named, instead
  of asking which number again.
- The 05:00 ops check counts a night done once any of its nightly runs sealed.
- Chart labels say a value once.

## [0.28.3] - 2026-11-19

### Fixed
- A number's history survives Business Model answers that don't change its values. Each series
  now has its own meaning (the total leaves out its breakdowns; a breakdown leaves out its name,
  cap and who is active): an answer such as the customer list, or a breakdown added, no longer
  restarts every series of the number. When a meaning truly changes, that series is read again
  in full instead of keeping only the last weeks. Forecasts wait only after a real change.
- Suggested answers on Home and in the chat set only the field they add on the record as it is
  when applied, never a copy of the whole record from the night they were found.

### Added
- `othor admin reread <slug> [--metric …]`: the next run reads those numbers again in full from
  the read-only sources (brings back history cut short before this release).

## [0.28.2] - 2026-11-19

### Changed
- Buttons: the page's main action stays the solid theme cyan; secondary actions that repeat on
  rows are soft cyan (`btn soft`: Home's Accept, Data sources' Manage); "Ask Othor AI" is a quiet
  AI button (white, a gradient edge) wherever it appears; an AI button that's off is plain grey.
- Top bars: no frames but the ⋯ menu's; Intelligence and System Health as plain text with thin
  dividers, their colour only in the ring and the count.

## [0.28.1] - 2026-11-19

### Added
- Sweep history (`/sweep/history`): every night since the first, a month at a time, from what
  each night stored (tests, new, open, resolved, money at stake, replay result); any past run
  opens at `/sweep?run=N`, not only the last seven.

### Changed
- A calmer look on every screen: tables without the grey header band, one card shape, roomier
  buttons (`--text-button`), a quieter side menu, onboarding and sign-in; numbers shown for
  information read label first with no box; Home leads with the morning's brief on one dark band.
- Sweep's words of time follow the run being read ("today", "yesterday" or its date).

## [0.28.0] - 2026-11-19

### Added
- Goals in the Business Model: a Goals section with each goal's state for the night, its chance
  and where the number is heading, and the briefs that watch it.
- Add a goal in one line in the Othor AI chat (prompt `goal_parse` v1): the owner's own figure
  and date are kept, the rest is suggested by code (targets from the company's own numbers:
  where it's heading, a stretch, last year's). One card with Apply and Suggest edits.
- Suggest a goal (no model) and a nightly Home question while a company has no goal.
- A goal's own chat changes it in a line, or removes it ("remove it", read by code).
- Setup drafts goals from targets quoted in uploaded files (prompt `goal_from_targets` v1),
  shown in the Business Model draft with their source and written at Confirm.

### Changed
- A fresh chat puts its reply box right under the opening; no closing line under the buttons.

## [0.27.5] - 2026-11-19

### Security
- Enterprise: MCP sign-in hardened (the consent screen shows where it sends you back and flags
  unrecognised apps; sign-in codes and refresh tokens can't be used twice; limits on client
  registration and token requests).

## [0.27.4] - 2026-11-19

### Fixed
- The brief's weather says Recovering only when a finding's own test ran and stopped firing; a
  finding closed because its check couldn't run is said plainly ("Two findings couldn't be
  checked tonight"). A same-day rerun says "resolved today". Runs sealed before 0.27.4 keep the
  old rule, so every run still replays byte for byte.

## [0.27.3] - 2026-11-19

### Added
- Ask: a `big_picture` tool returns the latest Big Picture report as stored (no model call).

### Changed
- Ask: the numbers tool says what each number is (a total for a period, a balance on a day, or
  worked out from other numbers), its period and its change on the last period.
- Data sources: Status shows the connection's health with when it was last read; a new Last
  updated column shows whether new data arrived.

## [0.27.2] - 2026-11-19

### Fixed
- System Health: Fresh says "daily sources" when it counts fewer than every source; Numbers no
  longer says "All N numbers computed" when some have no data yet; the System Health card in Ask
  carries each light's details.
- Intelligence's "Waiting on you" counts a check only while its question is open or set aside.

## [0.27.1] - 2026-11-19

### Changed
- No changes in the open core.

## [0.27.0] - 2026-11-19

### Added
- Enterprise: Othor MCP 1.0, the read-only tools for Claude, ChatGPT and other AI clients, with
  keys in Settings › MCP for AI and OAuth sign-in.
- Plug-ins can add an ASGI endpoint at an exact path (`Plugin.asgi`) and lifetime context
  managers (`Plugin.lifespans`); the tool gate's audit row takes extra fields; sign-in can
  return to the page that sent you there (a local path only).

### Security
- New dependency: `mcp==2.3.0` (the official MCP SDK) and its locked dependencies.

## [0.26.2] - 2026-11-18

### Added
- Ask answers four more questions from what the night computed: today's brief, System Health,
  Intelligence (how much Sweep can check, and what would raise it) and what's ahead.
- Questions for you: a pair question shows the two numbers' last 12 weeks side by side; a
  "which system is right" question shows the records as each source has them; both from the
  night's stored results, never read live or sent to a model.
- "More" on a question opens it alone in the same panel, with more rows and where it comes from.
- After Apply, the message says how Intelligence moves ("Intelligence 72% → 81%") when it does.

### Changed
- Every question carries Othor AI's suggestion by default, with Apply and Suggest edits only;
  no option lists and no "Needs you". Where Othor AI can't pick a side, its suggestion is
  "Skip for now": the question is set aside for a week and nothing changes.

## [0.26.1] - 2026-11-18

### Changed
- Onboarding's chats (Fix with Othor AI, the Conflict, the Sheets tab fix) work like the Othor AI
  chat: Othor AI's suggestion by default with Apply (its value computed, then applied in one
  click) and Suggest edits for anything else; no other choice buttons beside a suggestion.
- "My pick" reads "My suggestion"; blue is for buttons only in every chat (the owner's messages,
  badges, the avatar and links are neutral); Send is a normal-size button; no lines under the
  reply box.
- A change asked for in Ask is drafted at once in the Business Model chat, to review and apply.
- Business Model: the Tell Othor AI line went; "Chat to update" by the title opens the chat
  ("Update your Business Model"); provenance and history say "Othor AI chat".
- Home: Ask Othor AI left of Big Picture, which has its own icon. Look back: New report is the
  plain primary button.
- Data sources: Status shows the connection's health again; Last read is a chip, amber with the
  date the data stopped; the Newest data column went.

### Fixed
- The questions chat no longer shows the drafts note or a reply box once nothing is pending.

## [0.26.0] - 2026-11-18

### Added
- One Othor AI chat (`?panel=othor&subject=…`) for every purpose, opened in place from
  "Ask Othor AI" in every top bar: Questions for you as one message (Othor AI's picks, Needs you,
  one Apply = one Business Model version), Business Model changes (`ontology_change` v4, up to 5
  per message, each through the existing checks; today's values before and after read live),
  Home's proposals (answered from their evidence; Apply / Decline), and Ask v0.1.
- Ask v0.1 on a read-only tool registry (`othor.tools`, MCP-ready): numbers, metric, findings,
  sweep_coverage, business_model_history, questions; one gate (role, closed argument schemas, a
  `tool.called` event); prompts `ask_route` v1 and `ask_answer` v1; without a model, the
  question's words pick the tool.
- Live previews: a few real rows behind a choice, built by code from its names through the
  compiler's scope and run by the core's one reader (`othor.connectors.read`); sent `no-store`,
  never stored or sent to a model.
- A source's plain name (`source.display_name`, migration `0045_source_display_name`), suggested
  from its tables' labels and saved on Data sources › Manage.

### Changed
- The old Questions panel, the Business Model's change panel and Home's "Chat about this" panel
  are replaced by the chat; their old links open it.
- Onboarding's chats draw their drafts with the chat's parts.
- Home: Sweep as a table (Finding · Status · Used in · Impact); the Questions section removed.
- Data sources: Home's status words ("Updated", "Not updated since …") with a warning dot, and why
  a source has no newest date.
- AI usage: a menu item above Settings with this month's tokens (the side card removed).
- Discover: "Look again" is "Refresh suggestions".

## [0.25.0] - 2026-11-18

### Added
- Smooth lines on every chart (pages, emails, PDFs): a monotone curve through every value that
  never passes one; forecast bands curve with it; step charts stay stepped.
- Values on lines: each line's last value beside its name, and where they fit its highest, its
  lowest and a finding's own points (three a line, six a chart); hover any point on a page for its
  date and value.
- Settings › Charts: Smooth lines (on) and Values on lines (Key points · Off), a render-time choice
  that never enters a chart's spec, so stored results keep their bytes. Migration
  `0044_company_chart_style`.
- Every page's secondary actions in one ⋯ menu at the top right.

### Changed
- One type scale by role (label, meta, row, body, card, page, figure, lead); every size, line height
  and letter spacing in the CSS is a token, and a guard keeps it so.
- Home: the next four weeks sit under the briefs, titled "Next 4 weeks".
- Charts: the waterfall's unit and "axis from" no longer overlap; an end label slides along its line
  rather than sit on another.

### Fixed
- Enterprise Edition, Look back: a report made while the owner is on another page says so there,
  with its headline and Open.

## [0.24.2] - 2026-11-18

### Fixed
- Enterprise Edition, Look back: a finished report brings its top bar (PDF, Email, Regenerate)
  without a reload; the progress asks again at once when the owner comes back to the tab or page;
  a grouping named like the customer counts as the customer when none is marked (customers kept,
  lost and new, concentration and the budget now run); the PDF's sections flow instead of a page
  each.

## [0.24.1] - 2026-11-18

### Changed
- Enterprise Edition, Look back reports go deeper: every report opens with how much the number
  changed (years, months, halves); after the first results Othor looks further, up to four
  drill-downs inside the group that drove the change (picked by a model from options code lists,
  computed by code, frozen with the report so replay holds; without a model, the largest rise and
  fall). The outside check is the last section, an extra, never in the headline or summary.
  A suggested report plans every analysis the data can run. Apply sits on the steps' line.

### Fixed
- Look back on connected data: a growth question reads the sales number (it could read cash
  collected); a number worked out from others maps to the one it is built on and its subtracted
  parts count as deductions; a grouping on the number's own table is kept; no deductions section
  when nothing is deducted.

## [0.24.0] - 2026-11-18

### Added
- Enterprise Edition, Look back on connected data: the owner asks only a question; Othor picks a
  confirmed money number, the tables its confirmed join rules reach, its groupings and its
  deduction variant (stacked as minus; a filtered number only with the deductions its own filter
  reaches), counts the window's records and reads nothing until Apply. Then one read-only query
  (`othor/ontology/compiler/rows.py`: the compiler's scope, filter and personal-column guards, a
  500,000-row cap). The plan's Change switches to another number's records or to the confirmed
  numbers' monthly totals (no record read). Regenerate keeps the table; Read again reads anew.
- Suggested Look backs: up to three after each sealed night, from computed results only (a year or
  quarter closed, a finding open 8 weeks, a group's share that moved, a goal off track, the top five
  customers carrying more); the model only words the question, numbers from the evidence only.
  Make this report plans it; Dismiss is kept.
- What outside moved (with External Signals): each outside figure with a reason, tested on the
  report's own months (also the same month), its effect as a range in its own waterfall; the rest
  "tested, no link". On uploads too.
- What Othor AI would have caught: the nightly detectors replayed at each month-end on a connected
  report's records, the first month each finding would have fired.

### Changed
- Every Look back report's table is kept encrypted (DuckDB Parquet, AES-GCM, a per-company key);
  existing clear tables are sealed in place by the worker. Migration `e0004_look_back_source`.
- The analyses name the number in their sentences ("Net revenue went from …").
- External Signals' link test takes `min_lag` (the nightly test is unchanged, 1 to 6 months).

## [0.23.0] - 2026-11-17

### Added
- Enterprise Edition: External Signals, public figures that may lead the business's own numbers:
  the rupee against the dollar, euro, pound and yen (worked out from the ECB's euro reference
  rates), the World Bank's monthly cotton price, and a state's monthly rainfall (a NASA POWER
  model estimate). Diesel (PPAC) is listed and off until PPAC's permission.
  - Reasons come from the Business Model's names, never rows; each candidate is tested on the
    company's own history (fitted on the earlier two thirds, confirmed on the later third, one
    false-discovery pool at q = 0.01). A link that holds is a Home proposal, "Outside link"; Apply
    writes a versioned record, with Undo.
  - Every night, a linked signal whose last month moved beyond its usual range is a finding in
    its own pool, and the brief's Outside section shows at most two, beside the four ranked items.
  - Data sources lists each feed, its source and terms, its status for the company and when it
    was last fetched. The instance fetches once a day from the three hosts itself; nothing of a
    company's is sent. The stored values are a run input, so replay never fetches.

### Changed
- The engine's one-finding-per-number rule applies within a detection pool; a plug-in check with
  nothing to test leaves no line in Sweep's coverage. Inside results are byte-identical.
- Charts: a phone's stacked dumbbell names get the row's width (they were cut short); the extra
  decimal for repeating values applies to small shares only.

## [0.22.0] - 2026-11-17

### Added
- Enterprise Edition: Discover, groups of numbers the business isn't watching yet, found in the
  connected sources by table and column names (Collections, Dispatch and fulfilment, Pricing and
  discounts, Customer health, Procurement), each with a twelve-month preview computed read-only
  from the source; Switch on adds its numbers to the Business Model as one version, with Undo.
- Edit brief: "Findings come from", the Business Model's areas, each on or off.
- Plug-in hooks in the open core: after a scan, after a run, on the minute; Home proposal kinds;
  stored run inputs that replay reads; separate detection pools; a plug-in record type's part of
  the spec; brief sections; menu badges; two more slots; extra outbound hosts, listed on System
  Health.

### Changed
- Look back and Discover list their reports and groups as cards, like the Morning Brief.
- Look back reads a file with a column for each year (FY24, FY25, FY26 …) as one amount by
  financial year; every analysis the file can run starts ticked; a plan that can't run says why.
- An error message no longer stays over the page: it closes on the next click or request.

### Fixed
- An open-core install could fail to export a company (an Enterprise Edition table was named
  in the export list).
- The image's stylesheet was built without the Enterprise Edition's templates, so some spacing
  was missing on its pages.

## [0.21.0] - 2026-11-17

### Added
- Enterprise Edition: Look back, a decision report from a file of past sales (what moved the
  total, returns, mix, customers kept and lost, value per customer, concentration, next year's
  budget), as a page, a PDF and an email.
- Emails can carry a file attachment (SMTP and Postmark relays).
- A source-host guard for shared installs (`OTHOR_SOURCE_HOST_GUARD`, off by default): a database
  source may not point at a private network address, checked at save and on every connection.

### Changed
- The Ontology is called the Business Model on every screen and in every email.
- Home's weather banner: a soft colour for each kind of day and a tick when all is clear.
- Columns with personal details are left out of uploaded files by name before any value is read.

## [0.20.0] - 2026-11-16

Othor AI has run as a hosted service since 0.1; this release makes the whole product something
you can run yourself.

### Added
- Self-hosting: the `othor` image, `compose.selfhost.yml` with Caddy for HTTPS (Let's Encrypt,
  or Caddy's own certificate authority or your certificate on an internal network), PostgreSQL
  16, a one-shot database migration, a backup script and [the guide](docs/self-host.md). One
  company per install.
- System Health: one button on Home opens every light, from the source databases through the
  night's run to the morning's briefs, each coloured by urgency, with a nightly replay check.
- What's ahead cards in every brief: each headline number's range ahead, with its line chart and
  a plain confidence word.
- Enterprise Edition: the `othor-ee` image, with several companies on one install under an offline
  licence key.

### Changed
- A brief's title leads with what changed since the previous one; the archive keeps one row per
  brief and day.
- Every time is shown in 12-hour AM/PM with the time zone.
- Sweep states its false-discovery control in plain words ("at most 1 in 100 could be chance");
  the rate and method sit behind an (i).
- The rising-variance chart labels its band "middle 80%".
- Emails and pages name the install's own support address, or the person who runs it.

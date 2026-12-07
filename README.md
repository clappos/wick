# Wick v9 — Bill Intelligence & Forecast Lab

This version **adds historical-bill forecasting without removing any prior features**. It builds on Wick v8, including the Personal / Workplace & Industry energy spaces, devices, running estimates, weather scenarios, savings experiments, bill uploads, PDF and CSV reporting, roles and company separation.

## Quick start

**Try the standalone phone demo:** open `Wick_v9_Interactive_Demo.html` in a modern browser. The new **Forecast** tab lets you enter bill values, import a CSV, load clearly labeled synthetic sample bills, and see indicative next-period costs. Its simple client-side forecast uses recent bill history. It runs without a Python server and stores changes **only in that browser**. It does not sync with the main app.

**Run the complete multiuser Wick app:** requires Python 3.11+.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Set SESSION_SECRET to a persistent cryptographically random value before deployment.
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000`, register, add a building, and open **Forecast Lab** from the sidebar. Windows PowerShell session secret example:

```powershell
$env:SESSION_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## What's new

- **Forecast Lab:** next billing-period projected electricity usage (kWh), cost (CI$), indicative range, and an explanation of the pricing basis.
- **Import 1–60 bills at once:** CSV columns `period_start,period_end,usage_kwh,total_kyd`. Optional `outdoor_temp_c` representing **average outdoor temperature over the billing dates**, not today's weather. Date format `YYYY-MM-DD` and costs in CI$. Duplicate date ranges are skipped.
- **Prediction validation:** expanding-window, one-bill-ahead historical backtests; reports WAPE (weighted absolute percentage error) when at least three holdout checks exist, typically six or more non-overlapping bills. Compares against a simple recent-history baseline. The app can fall back to the baseline if the regularized model clearly underperforms in backtests.
- **Normalized energy usage:** model trains on actual kWh per billed day instead of confusing a 28-day bill with a 31-day bill.
- **Optional past weather matching:** use city search or the browser's optional geolocation permission to fetch past daily outdoor temperatures, then aggregate to exactly match each full billing period. Coordinates are not stored in account tables.
- **Conditional weather learning:** with at least 12 valid matched bills, meaningful outdoor-temperature variation and an entered **expected mean outdoor temperature for the future whole period**, a regularized model can learn an observed heat response. Otherwise, it uses bill history only. A hot day is NOT treated as an entire hot month.
- **Data-quality warnings:** demo data, missing history, stale data, overlaps, inability to use weather, and weak validation are displayed explicitly.
- **Phone demo:** new bill entry, 12 synthetic sample months, historical electricity chart, next-bill estimate, errors, CSV upload and separate Personal/Industry histories.
- **All original v8 features preserved** with additive database migrations for optional period temperature and its source.

## How the forecast works

With 3–7 valid bills, Wick uses a simple 50% / 30% / 20% weighted recent daily-energy forecast. With 8+ bills, it fits a regularized trend-and-seasonality regression using the historical bill midpoints. If weather-adjusted input is complete, suitable, and explicitly requested, it may add a regularized cooling-degree-temperature feature. It does not use weather measured in the future. Holdout backtests are bill-only, preventing leakage of actual future weather into historical quality metrics. If the advanced regression's backtest performance is materially worse than a simple baseline, the final prediction uses the simpler baseline.

**Limits:** This is still an MVP. A small number of monthly bills cannot reliably identify appliance-level demand, sudden changes in occupancy, equipment faults, or future tariffs. Weather reanalysis is an approximate gridded temperature dataset, not a sensor at the building. WAPE on a handful of past bills does not establish a production performance guarantee, and indicative ranges are **not calibrated statistical confidence intervals**. The phone demo deliberately uses a smaller recent-use model than the server's seasonal model. The server's method and bill provenance are clearly labeled.

## Weather licensing and user consent

Weather matching is opt-in and calls Open-Meteo archive endpoints. Review provider licensing before commercial deployment: the publicly hosted free service generally prohibits commercial use without the appropriate terms. City search/location selection involves sharing coordinates with the service provider, but Wick itself does not store coordinates in the database for historic-weather matching. It stores **only period-average temperature and source**. Use HTTPS for browser geolocation in a hosted version.

## Security and deployment

The complete app is a **local MVP**, not production-hardened. Before serving customer utility bills commercially, add HTTPS, managed credentials, encryption at rest, secure backups, virus scanning for uploads, email verification and reset, MFA, rate limiting, audit history, privacy/retention controls, monitoring, full secure-hosting review and the required licenses. Do not use real customer billing documents in the standalone browser demo on shared devices. It uses browser local storage, not a secure private backend.

## Tests

```bash
python -m pytest -q
```

Current suite: 41 passing tests, including new forecasting, temperature matching (with network mocked), multi-company separation and CSV import. Open-Meteo weather correctness and forecast accuracy on real Cayman bills **have not been field-validated**.

---

# Wick — Energy made simple. (v8 design upgrade)

Wick is the new **working brand name** for the full energy analytics platform, built on the previous WattsUp v7 source code. This update **preserves the existing app and its endpoints** and layers a premium responsive visual identity, at-a-glance energy overview, and shortcut navigation on top.

## What's new in v8
- New evergreen / warm-white Wick visual identity, favicon, refined cards and navigation.
- Updated responsive phone demo: personal and industrial spaces, live estimated running meter, at-a-glance projected monthly/daily costs, temperature scenario, contextual energy brief, and anchored section shortcuts.
- Updated authenticated website: consistent Wick branding, three overview KPI cards, jump links, improved mobile spacing.
- **No functional modules removed.** Device creation/edit/removal, 39-device catalog, separate budgets/spaces, climate scenarios, opt-in location weather, bill uploads, forecasting, Savings Lab, budget actions, PDFs/CSV, user accounts and roles all remain.
- **Estimates remain estimates.** Appliance ratings, load factors, weather-response coefficients and tariff settings should be calibrated against measured data and CUC bills. Weather API commercial licensing and trademark clearance remain outstanding.
- Local demo keeps existing `wattsdupV5` storage key intentionally, to load data saved in older editions. This is a backwards-compatibility measure, not an old brand endorsement.

### Try it
- Open `Wick_Interactive_Phone_Demo.html` in a browser to explore a **standalone demo**. It can save locally, but does not sync across devices.
- Install `requirements.txt`, then run `uvicorn app.main:app --reload` to access the **full app** at http://127.0.0.1:8000. The full app has logins and a backend; hosting is required to use it across devices.

---

# Wick ⚡ — v7 Weather-Aware Energy Studio (working name)

> **Brand caution:** An existing EV-charging application uses *Wick* and claims registered trademark protection for the name and logo. The new branding is **provisional** only, not trademark clearance. Investigate naming before a commercial launch.

## New in v7: opt-in local weather

- **Use my location:** On supported HTTPS browsers, tap the button in the Seasonal Intelligence section. The browser prompts for location permission, then reads current outdoor temperature and humidity through Open-Meteo.
- **Manual city search:** Type a city (such as George Town), choose the correct search result, then retrieve weather. Works without providing location permission.
- **Personal and Industry are independent:** In the browser demo, each space has its own last selected place and weather snapshot. In the FastAPI app, users explicitly apply the retrieved temperature to the chosen space; they can search a different place for each space.
- **Heat-adjusted budgets:** The obtained current outdoor temperature is used as an editable **scenario** for the existing temperature-sensitive appliance model; this is not a statistically reliable whole-month forecast. User-entered heat-response coefficients are illustrative until calibrated to actual power measurements and bills. The budget recommendations recalculate with the new scenario.
- **Privacy:** The app does not persist geographic coordinates to account records. Location permissions are optional and the city-search alternative requires none. Requests transfer coordinates to the weather provider, and hosting infrastructure may capture access logs; disclose these details to users in a production privacy notice.
- **Availability:** Weather lookups require a network connection. Browser geolocation usually requires HTTPS or a localhost origin. If weather is unavailable, the manual temperature slider/scenario still works.
- **Commercial API use:** Open-Meteo's public free API is licensed for **non-commercial** use. Obtain the correct commercial subscription/license or switch to an appropriately licensed provider before selling this product. Implement caching, rate limits, provider-failure handling, and secure configuration for production.

### Two ways to try v7

1. **Phone preview:** open `Wick_Interactive_Phone_Demo.html` in a modern browser. City weather lookups require internet; geolocation may be restricted for files opened locally, so host it on HTTPS for the full permission flow.
2. **Full app:** start `uvicorn app.main:app --reload` after installing `requirements.txt`, then navigate to **My energy spaces → Seasonal Intelligence** to use city search or location permission and click **Apply climate** to save that space's temperature scenario.

### Source coverage

- New `app/weather.py`: validated backend queries and JSON mapping.
- New `/api/weather/current`, `/api/weather/search`: authenticated weather proxy routes.
- New `app/static/weather.js`: explicit location-permission workflow and city picker.
- `tests/test_weather_v7.py`: validation, access, error behavior, and city search tests.

---

# wattsup. ⚡ — Personal & Workplace Energy

**Wick v6** is an interactive, local-first energy estimation and bill-analysis MVP with separate **Personal** and **Workplace & Industry** spaces.

## Try it on your phone (no installation)

Open **`Wattsd_Up_Interactive_Demo.html`** in a modern browser. It has working device switches, an estimated running meter, a 39-item device library, custom devices, personal settings, electricity-cost forecasts, and Savings Lab, Cayman heat model and Smart Budget Coach. Demo changes live in that browser's local storage; they do **not** sync between devices or to the main app. The demo can import your earlier WattSpace v4 browser settings when run under the same origin.

## Changes in v6

### New in v6: Seasonal Heat & Smart Budget Coach

- **Cayman heat scenarios:** choose any month or enter a custom outside temperature (15–42°C in the full app, 20–39°C in the phone demo). The 12 displayed monthly climate temperatures are **illustrative**; they are **not live weather, historical observations, or official climate normals**.
- **Temperature-sensitive electrical usage:** an example AC compressor is assumed to consume **6% more electricity per 1°C above 27°C**; refrigeration defaults to **3% per 1°C**. These *illustrative configurable coefficients* should be calibrated with actual equipment/bill or meter readings. A television or bulb does not automatically change power with weather. The modeled effect is capped to avoid extreme extrapolations. The climate multiplier reflects *average energy* and should not be mistaken for a measured instantaneous power value.
- **Season comparison:** a 12-month chart displays hypothetical costs with unchanged device schedules and tariffs, letting the user see higher summer cooling load scenarios.
- **Smart Budget Coach:** compares modeled monthly consumption with your budget. It suggests safe, prioritized reductions in operating **hours per day** for discretionary equipment, with indicative time windows. The phone demo includes a one-tap **Apply hours** action; in the server app adjust the device's hours manually after reviewing suggestions.
- **Practical unplug reminders:** flags some noncritical equipment (e.g., game consoles and monitors) as suitable to unplug when idle. No numerical standby savings are claimed without measured standby power. Refrigeration, medical/safety equipment, servers, essential pumps and networking are excluded from unplug recommendations. Follow manufacturer instructions and workplace safety procedures.
- **Important tariff nuance:** shifting the same number of hours to a different time does *not* reduce consumption or costs at a flat energy rate. A demand-billed customer may have separate peak-demand implications, not modeled in the Smart Budget Coach. Device predictions exclude fixed charges and may omit demand charges and tariff-specific extras.
- **Separate spaces:** changing the climate assumptions in Personal never changes Workplace & Industry. The full app settles existing running estimates before applying new weather settings, preserving old energy history at the prior assumptions.

The core seasonal and budgeting features run with deterministic calculations; they do **not** require an AI key. They are an early planning tool, not calibrated forecasting or live CUC meter data.


- **Wick branding:** new wordmark, refined visual style, updated reports and application title.
- **Savings Lab:** select any device and simulate reducing its scheduled runtime by 0–60%; displays hypothetical savings per month and per year.
- **Energy breakdown:** ranks the highest estimated monthly-cost devices and visualizes their share of the chosen space's energy estimate.
- **Export device costs:** download a separate CSV for Personal or Workplace & Industry, with wattages, voltages, schedules, load factors, rates, modeled kWh and costs.
- **Full separation:** personal data is user-specific; workplace equipment is company-shared with editor controls. The two running meter totals remain independent.
- **More comfortable mobile UI:** polished spacing, prominent estimates, touch-friendly cards, and reduced-motion support.

**Important:** Wick is an **estimated-energy tool**, not a live connection to a CUC smart meter. It has no guaranteed savings. The sample CI$0.33/kWh is not an official or universally applicable tariff; replace it with the correct applicable bill rate. Real bills may have demand charges, fuel surcharges and fixed charges not reproduced by the device calculator. Supply voltage alone cannot determine power usage. Name and trademark availability have **not** been checked.

---


# Wick ⚡

An executable **local-first SaaS MVP** for analyzing electricity costs in the Cayman Islands. Includes secure-account basics, company-separated buildings, utility-bill uploads, human-verified extraction, trend dashboards, a statistical forecast, recommendations, PDF and CSV reports, and invitation-based team access.

![status](https://img.shields.io/badge/status-MVP%20pilot-blue)

## Run it

Requires **Python 3.11+**. On Windows, use PowerShell; on macOS/Linux, use Terminal.

```bash
cd wattsd_up_app
python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Set a random session secret. On macOS/Linux:

```bash
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
```

On Windows PowerShell:

```powershell
$env:SESSION_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Start the server:

```bash
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** and create an account. Select **My energy spaces** in the sidebar to switch between **Personal** and **Workplace & Industry**. The separate **Bill analytics** dashboard still supports adding buildings, bills and 12 clearly marked synthetic sample bills.

**Image-based OCR:** install the operating system package **Tesseract OCR** and ensure the `tesseract` command is on your PATH. PDFs with extractable text work without Tesseract. If OCR fails, the manual form still works.

## Features

| Area | Implemented |
| --- | --- |
| Accounts | Registration, login, salted PBKDF2 passwords, signed sessions, form CSRF protection |
| Organizations | Data separated by company, invitation-based editor/viewer access |
| Buildings | Multiple buildings, building types, areas, hours, configurable tariffs |
| Bills | PDF/image upload, best-effort text/OCR extraction, explicit human review, edits, deletions |
| Analytics | Trend chart, historical totals, cost/kWh, abnormal daily usage and unit-cost flags |
| Forecasts | Weighted recent usage with 3–7 bills; ridge trend/seasonality model with 8+ bills |
| Recommendations | Actionable prompts, demand-charge awareness, transparent illustrative savings scenarios |
| Reports | Download PDF executive summary and Excel-compatible CSV |
| Optional AI text | Opt-in LLM-written analysis of aggregate numbers only, requires OpenAI API key |
| Personal & industry spaces | Separate private personal and shared company equipment; independent settings and meters |
| Add/edit/remove devices | Preset equipment and custom machines, live cost calculation, searchable library |
| Evaluation | One-click synthetic sample data, test suite |

## Optional AI-written insight

The core app needs **no AI API key**. Its forecasts use a local statistical prediction model. For a narrative summary:

```bash
pip install openai
export OPENAI_API_KEY="your-secret-key"
# Optional: export OPENAI_MODEL="gpt-4.1-mini"
```

The AI request is only made when someone explicitly presses **Generate AI summary**. The request contains building type, monthly aggregate consumption and cost, and forecast values. No PDF, uploaded image, name, address, or billing account number is sent.

## Electricity pricing: very important

CUC does **not** have one universal per-kWh price. Rate classes and billing components can include energy rates, fuel cost adjustments, fixed charges, and, for applicable customers, demand charges. **Enter the applicable rates from your own bill** under Settings. These user-entered rates affect projected costs, not stored historical bill totals.

If energy/fuel rates aren't supplied, the app forecasts bills using the historical **blended effective cost/kWh**. In that case the output is explicitly *not* an official tariff calculation. Demand charges are included in projections only when a demand rate and latest billed demand kW have been entered. Government duties and other charge structures may not be modeled separately; don't treat estimates as a bill reproduction.

CUC references:
- https://onlineservices.cuc-cayman.com/hc/en-us/articles/7227102242450-Standard-Billing-Rates-Effective-June-1-2026
- https://onlineservices.cuc-cayman.com/hc/en-us/articles/4402153995666-Demand-Rates

## Test it

```bash
pip install pytest httpx
python -m pytest -q
```

## Local data

By default, the SQLite database is created at `data/energy.db` and uploaded files under `data/uploads/` (both gitignored). To use a different location, set `ENERGY_DB_PATH` and `ENERGY_UPLOAD_DIR` **before** running the application.

### Before any production or paying-customer deployment

This is a functioning MVP, **not a production-hardened financial/energy data platform**. Priorities:

1. Use HTTPS and set `COOKIE_SECURE=1` with a stable strong `SESSION_SECRET` in a secret manager.
2. Replace local SQLite/file storage with a managed database and encrypted private object storage, including tested backups and disaster recovery.
3. Add email verification, password reset, multifactor authentication, login throttling, a reverse proxy request limit, audit logs and file malware scanning.
4. Obtain a full security review, pentest, privacy review under the Cayman Islands Data Protection Act and appropriately scoped retention/deletion controls.
5. Validate billing extraction against genuine redacted CUC bill layouts and account for the precise customer's rate class and effective tariff dates.
6. Test forecast errors against adequate historical data before marketing forecasting accuracy or calculated savings.
7. Build a compliant, **authorized** utility-data integration if the utility offers suitable data access; this demo does not scrape My CUC.
8. Add alert delivery (email/SMS) and user-configurable notification preferences. The present app shows alerts **in the dashboard** only.

### Honest limitations

- Bill OCR is a heuristic: **never accept extracted figures without user review**.
- Financial savings from 5%/10% reductions are only illustrative mathematical scenarios.
- A monthly bill cannot reveal which specific appliance caused consumption changes.
- No real-time smart-meter API or IoT sensors are included.
- The pilot does not currently store encrypted database contents at rest.
- The model's usage range is heuristic, **not** a calibrated confidence interval.
- The app assumes bill totals have been entered in **Cayman Islands dollars (CI$)**. Verify original bill currency.

## Project structure

```
app/main.py         FastAPI endpoints, authentication, application workflows
app/db.py           Company-isolated SQLite data storage
app/analytics.py    Forecasting, trend alerts, recommendations, SVG charts
app/extract.py      PDF + image text extraction
app/reports.py      PDF and CSV creation
app/security.py     Password hashing and CSRF support
app/templates/      Dashboard and form HTML
app/static/         Responsive CSS, browser JS and favicon
tests/              Automated checks
```

## License

MIT; see `LICENSE`. This prototype is not associated with or endorsed by Caribbean Utilities Company, Ltd.

## Older device and bill analytics (retained)

The responsive interface has been redesigned using system fonts, subtle iOS-style cards,
translucent navigation and an iPhone-friendly device page. The design is **independently
created, not affiliated with Apple**.

After login, go to **Devices** to:

1. Choose **Home** or **Workspace** and search among **39 example appliance presets**.
2. Add an appliance to a specific building. You can add several of the same type.
3. Expand **Adjust usage & details** for a saved device to edit its name, room/zone,
   nominal supply voltage (V), active power (W), hours/day, days/month, load factor
   (%), and quantity.
4. See its estimated monthly kWh and CI$ cost, and the sum across all saved devices.
5. Change the **device electricity rate (CI$/kWh)** to match the **variable** per-unit
   electricity charges on an actual CUC statement; this rate is separate from the
   building-level rate assumptions used by the bill forecast.
6. Export a CSV of the device assumptions and resulting estimates.

The **standalone interactive demo** file `Wick_Interactive_Phone_Demo.html`
works without a Python server and can be opened in a modern browser. Its data is
stored only in browser local storage and is *not synchronized to the SaaS app*.

### Exact device calculation

```text
Estimated monthly kWh =
  (input electrical power W / 1000)
  × scheduled operating hours per day
  × days in the modeled month
  × estimated active-load factor (0 to 1)
  × number of devices

Estimated monthly running cost (CI$) = monthly kWh × selected variable rate (CI$/kWh)
```

**Important:** The initial `CI$0.33/kWh` is a clearly labeled **illustrative
example**, NOT a CUC tariff or a guaranteed current all-in price. Device presets
and usage schedules are likewise illustrative. For reliable model-specific
estimates, users must replace default W, hours, and load factor with the actual
appliance **electrical input** rating, EnergyGuide/ENERGY STAR kWh label, or meter
readings. A device's supply voltage alone does **not** determine its power usage.
Compressor and thermostat-driven appliances cycle; their operating duty varies
with conditions. The estimator does not infer device-by-device consumption from
monthly bills, nor does it model peak demand fees, monthly facilities charges,
all utility riders, or eligibility-based relief credits. It cannot guarantee any
energy savings. Large-commercial tariffs may charge by peak kW, so additional
modeling is required to estimate full bill impacts.

CUC's [standard rate schedule effective June 1, 2026](https://onlineservices.cuc-cayman.com/hc/en-us/articles/7227102242450-Standard-Billing-Rates-Effective-June-1-2026)
reports base energy charges of CI$0.1387/kWh for residential Rate R and
CI$0.1549/kWh for commercial Rate C, **excluding** fuel, duty, renewables and
other applicable fees. The rates and credits can change, so always confirm against
**your own latest bill**. The Cayman Islands Government extended residential
fuel assistance through **December 31, 2026**, with eligibility conditions; the
app does not assume that credit applies to every unit consumed.

CUC also confirms [nominal 120/240 V, 60 Hz supply](https://onlineservices.cuc-cayman.com/hc/en-us/articles/4402154065938-Power-Specifications)
for typical domestic properties, and additional voltage classes for commercial
properties. The estimate equation follows the usual [power × operating time](https://www.pubs.ext.vt.edu/2901/2901-9014/2901-9014.html)
method, with explicit duty cycling and quantity.

Run `pytest -q` to run account, billing, extraction, cost-math, migration, tenant-isolation,
permissions and device workflow tests.

## Legacy v3 bill dashboard — personalization and running meter

Version 3 improves the soft, native-feeling dashboard on iPhone and desktop and adds:

- **User-specific personalization:** each logged-in user can choose a greeting nickname and an Ocean Blue, Coastal Mint or Soft Violet accent; each user can set their own **monthly CI$ budget for each building**. Open **Overview → Personalize**. These settings do not change a different team member's profile.
- **Running estimate:** a dark, animated meter displays modeled **kW right now, energy used in kWh, accumulated estimated CI$ cost, CI$/hour, and active tracking duration**. The readings animate while tracking runs, including across page refreshes.
- **Manual device switches:** open **Overview** or **Devices**, toggle modeled appliance states on/off, and choose **Start**, **Pause** or **Reset**. The server stores active states and settles elapsed estimated energy before any state, load, or price edit. Read-only team members can view, but cannot control the estimate.
- **Phone-first standalone demo:** open `Wick_Interactive_Phone_Demo.html` without Python to try the design, live-animated estimate, profile settings, 39-device library, rates, cost calculations, and device editing. The demo uses browser local storage, not your account database; the main app must run on a server to sync company data.

### Important: the running meter is NOT a real CUC reading

The meter is a **simulation based only on manually selected device states**; it does **not** read a smart meter, appliance-level sensor, Wi-Fi equipment, or data from My CUC. A device stays modeled as on until someone switches it off, even if you close the browser. Costs can continue accruing during that time if **Start tracking** remains active. Pausing stops accrual; resetting clears the running estimated totals but leaves saved devices intact.

Power used while an appliance is marked on is modeled as `electrical input watts × assumed active-load factor × quantity`. For example, a 1400 W AC with a 55% duty factor counts as a **770 W average modeled load**, not as a precisely measured instantaneous draw. The continuously increasing energy is `average modeled watts × elapsed hours / 1000`; estimated cost adds energy × the user-entered variable CI$/kWh rate. Previous estimated costs are retained if the rate changes. Monthly device estimates separately use the configured operating schedules.

**Accuracy depends entirely on manual inputs** and excludes demand charges, fixed fees, power factor, actual transient loads and any utility-specific billing adjustments. For physical live meter readings, obtain an authorized utility-data integration or separately install calibrated hardware and validate it. Do not market the modeled meter as live utility telemetry.

### Full test suite

```bash
python -m pytest -q
```

The test suite includes deterministic energy accumulation, pausing/resetting, rate changes over time, permission boundaries, company data isolation, profile personalization, and database migration.

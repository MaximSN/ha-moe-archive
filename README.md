# MOE Archive

Home Assistant custom integration for keeping an independent SQLite archive of MosOblEIRTS account data: invoices, payments and water meter readings.

## Status

Early prototype. This first version creates the integration config entry and initializes the SQLite database. Automatic collection, notifications and dashboard cards are planned for later versions.

## Installation

The repository is intended for installation through Home Assistant Marketplace. Until the repository is published as a compatible Marketplace repository, it can also be installed manually by copying `custom_components/moe_archive` into `/config/custom_components/`.

After installation, restart Home Assistant and add **MOE Archive** from Settings → Devices & services.

## Configuration

Enter the personal account code used by the source integration, for example `32282485`.

## Data storage

The database is created at:

```
/config/moe_archive.db
```

It is independent of the source integration and is not stored inside the integration directory. Do not delete this file if you want to retain the archive.

## Planned features

- Archive invoices and payments with duplicate protection.
- Keep a separate reading history for each meter.
- Calculate monthly hot- and cold-water consumption by summing the configured meter pairs.
- Create a persistent reminder when meter readings have not been submitted during the submission window.
- Provide dashboard statistics and monthly charts, including a grouped bar chart for water consumption.

# Medical Store Management System

A pharmacy desktop application for a single store with one or more computers
sharing a SQL Server database. Manages medicines, suppliers, purchases, sales, sales
returns, batch-level stock/expiry, and gross profit reporting,
with two staff roles: **Admin** and **Cashier**.

See [`.claude/CLAUDE.md`](.claude/CLAUDE.md) for the full requirements,
schema, and conventions this project follows.

## Tech stack

- **Language:** Python 3.11+
- **GUI:** Tkinter (`ttk`)
- **Database:** Microsoft SQL Server, via `pyodbc`
- **Auth:** `bcrypt` password hashing; roles enforced by SQL Server logins and GRANT/DENY
  (the UI only hides screens for convenience)

## Project structure

```
backend/     Database access, models, repositories, services (business logic)
frontend/    Tkinter windows, reusable UI components, styling, resources
database/sql/  Ordered SQL scripts to create the database from scratch
tests/       Automated tests for backend and frontend modules
```

Each desktop connects to SQL Server using the signed-in staff member's SQL login.
In server mode the desktop app also accepts encrypted cashier registration requests.

## Setup

1. Create and activate a virtual environment, then install dependencies:

   ```
   pip install -r requirements.txt
   ```

2. For a preview without SQL Server, run `python -m dev.preview`. Preview accounts persist in
   `%APPDATA%/MedicalStore/preview_accounts.db`. The sample store data resets each session.

3. For the regular app, copy `.env.example` to `.env` and set your SQL Server instance.
   SQL Server must accept both Windows and SQL Server authentication. Use a Windows account
   with setup rights for the first run or a schema repair. At startup the app checks
   the configured database, creates it if needed, and adds missing tables before
   displaying account setup or sign-in. No separate database setup command is needed.

   ```
   python -m frontend.main
   ```

4. On the server or standalone computer, create an Admin when prompted. Sign in
   after saving. Each launch checks for an Admin row in the database. Cashiers
   do not prevent recovery if all Admin rows were deleted. A disabled Admin still
   counts. If SQL Server still has the old database user, pick a new username.

## Deployment

Run `python -m frontend.main` on each computer. Protect the local `.env` from
unauthorized changes. Never put staff passwords in it.

### Standalone

```dotenv
APP_MODE=standalone
DB_SERVER=.\SQLEXPRESS
DB_NAME=MedicalStoreDB
```

Standalone is the default. Both standalone and server modes require a local Windows
shared-memory SQL connection. The app checks the [transport reported by SQL Server](https://learn.microsoft.com/en-us/sql/t-sql/functions/connectionproperty-transact-sql).
Use a trusted Windows operator with database setup and login provisioning rights.
Use Settings → Manage Users to add staff or change roles on this computer.

### Server

Install on the SQL Server computer. Replace the example DNS name and paths.

```dotenv
APP_MODE=server
DB_SERVER=.\SQLEXPRESS
DB_NAME=MedicalStoreDB
REGISTRATION_HOST=pharmacy.example.org
REGISTRATION_PORT=8443
REGISTRATION_CERT=C:/PharmacyTLS/server-chain.pem
REGISTRATION_KEY=C:/PharmacyTLS/server-key.pem
```

1. Enable shared memory locally and TCP/IP for clients. Use a fixed SQL port and
   a SQL Server certificate trusted by clients for the server DNS name. Limit the
   SQL and registration ports to the pharmacy network.
2. Use a registration hostname that resolves to this server's LAN address. Supply a
   matching TLS certificate chain and private key in PEM format. Keep the key outside
   the project with read access limited to the server operator. Never copy it to clients.
3. Launch the app first on the server. It initializes the database, restricts direct
   user-table writes and installs the client lookup and password procedures. Keep
   the server app open for cashier registration. Existing staff can still sign in
   while only SQL Server is running.
4. Have the SQL administrator map the client operators' Windows group to the
   `store_client` database role. This example assumes a new domain group.
   Replace the group and database names and skip creation of principals that exist.

```sql
USE master;
CREATE LOGIN [DOMAIN\PharmacyClients] FROM WINDOWS;
USE [MedicalStoreDB];
CREATE USER [DOMAIN\PharmacyClients] FOR LOGIN [DOMAIN\PharmacyClients];
ALTER ROLE store_client ADD MEMBER [DOMAIN\PharmacyClients];
```

Client Windows identities need only lookup access through this role. Do not grant
them SQL administration, database ownership, user-table writes or login creation.
Keep privileged server Windows accounts off clients. Staff still sign in with their
own application accounts.

### Client

```dotenv
APP_MODE=client
DB_SERVER=tcp:pharmacy.example.org,1433
DB_NAME=MedicalStoreDB
REGISTRATION_HOST=pharmacy.example.org
REGISTRATION_PORT=8443
```

Use the actual central SQL port and the same database name as the server.
Install the SQL certificate's CA in Windows. The [ODBC connection validates the certificate](https://learn.microsoft.com/en-us/sql/connect/odbc/dsn-connection-string-attribute).
Registration uses [Python TLS verification](https://docs.python.org/3/library/ssl.html#ssl.create_default_context).
For a private registration CA, set `REGISTRATION_CA=C:/PharmacyTLS/ca.pem` to its public CA file.

On the first visit, sign in with any existing account or choose **Create Cashier Account**.
An active Admin enters their credentials to approve the cashier. The server checks
the credentials and creates only a cashier. Registration returns to sign-in.
After successful registration or sign-in, a per-store marker in
`%PROGRAMDATA%/MedicalStore` hides the welcome option. Allow clients to write that
folder. The marker contains no credentials and has no effect on Admin setup or permissions.
An Admin can still add cashiers from Settings. Use the server for role changes
and activation. If a connection fails, check the host, certificates, Windows group
and database availability, then retry. A client never runs SQL initialization.

## Where files go

`%APPDATA%/MedicalStore/` holds the rotating log file `medicalstore.log`. Logins (never passwords), sales,
purchases, returns, stock changes with their reasons, backups and unexpected errors are logged there.
Backups are written as `MedicalStore_YYYYMMDD_HHMMSS.bak` to the folder chosen in Settings. The SQL Server
service account needs write access to that folder.

## Frontend

Tkinter only (`ttk` just for combobox/scrollbar/treeview). Structure under `frontend/`:

- `styles/theme.py` — colors, fonts, badge/tile palettes (single place to restyle).
- `components/` — reusable widgets (buttons, badges, inputs, tables, dialogs, charts, sidebar, navbar).
- `windows/<feature>/` — one screen (or dialog) per feature; `main_window.py` builds the services from the
  logged-in session's connection and swaps pages.
- Icons are glyphs from the Windows `Segoe MDL2 Assets` font, so the UI targets Windows 10/11.

Run the tests (the screen tests need a display; they skip without one): `pytest`

### SQL Server integration tests

Run `python -m scripts.test_sql_server -m integration` from the project root.
Omit `-m integration` to include unit and screen tests. The runner uses local
`.\SQLEXPRESS`, ODBC Driver 17, mixed authentication and a Windows account
with permission to create and drop databases and logins. The SQL Server service
needs write access to the project folder for a temporary backup.

The runner creates a random `StoreTest_` database, applies the SQL scripts twice,
and provisions the first admin through the application. Tests cover repository
queries, constraints, role permissions, transaction rollbacks, concurrent sales
and payments, and backup and restore. The runner removes its test database
and login on exit. The restore test only runs in the disposable database.
No changes to `.env` are needed.

## Purchase prices and profit

Start the updated server or standalone app with `python -m frontend.main` before opening clients.
It adds the new price and return fields automatically. Older invoices use their saved unit cost and pack sizes.

Set selling prices in Medicines. In New Purchase, select Unit, Strip or Box and enter the supplier's price
for that pack. Blank prices are calculated from the pack sizes. Click an invoice to review the prices and
batches or record a payment.

In Reports, open Profit and choose Custom range. Set From Date and To Date, then choose Check Profit.
Both dates are included. The selected profit dates are
independent of the sales and purchase filters. Choose Use profit dates to apply the checked
period to both reports. Day, Week, Month and Year are also available.
Weeks run Monday through Sunday. Net sales exclude tax and reflect discounts
and refunds. Gross profit equals net sales minus the original batch cost of the units sold.

Returns affect profit on the refund date. A resellable return reverses its original cost. A damaged return
keeps that cost as a loss. Earlier versions did not record the condition, so older returns are treated as
resellable.

## Scope notes

- A `customers` table exists. `sales.customer_id` is optional, so a walk-in sale has no customer.
- Sales returns (`sales_returns` / `return_items`) are in scope: a return
  restores quantity to the originating `inventory_batches` row.
- Stock is always read from `inventory_batches` (FEFO — First-Expiry-First-Out),
  never recomputed from purchases minus sales.

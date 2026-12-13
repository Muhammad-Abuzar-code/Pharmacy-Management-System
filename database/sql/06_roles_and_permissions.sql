-- Database-level role enforcement: each app user authenticates as their own
-- SQL Server login, mapped to admin_role or cashier_role below. This is what
-- makes an admin-only action fail even if the Tkinter UI were bypassed.
USE MedicalStoreDB;
GO

IF DATABASE_PRINCIPAL_ID(N'admin_role') IS NULL
CREATE ROLE admin_role;
IF DATABASE_PRINCIPAL_ID(N'cashier_role') IS NULL
CREATE ROLE cashier_role;
GO

-- Admins: full access to every application table.
GRANT SELECT, INSERT, UPDATE, DELETE ON categories        TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON medicines         TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON suppliers         TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON supplier_payments TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON purchases         TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON purchase_items    TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON inventory_batches TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON sales             TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON sale_items        TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON sales_returns      TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON return_items      TO admin_role;
GRANT SELECT ON users TO admin_role;
DENY INSERT, UPDATE, DELETE ON users TO admin_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON customers        TO admin_role;
GO

-- Cashiers: record sales, read stock/medicines to fulfill a sale, no access
-- to purchasing, supplier data, user management, or reports.
GRANT SELECT             ON medicines         TO cashier_role;
GRANT SELECT             ON inventory_batches TO cashier_role;
GRANT SELECT, INSERT     ON sales             TO cashier_role;
GRANT SELECT, INSERT     ON sale_items        TO cashier_role;
GRANT SELECT, INSERT     ON customers         TO cashier_role;
-- A sale deducts stock, so the cashier may change only the quantity columns.
GRANT UPDATE (total_base_quantity, updated_at) ON inventory_batches TO cashier_role;
-- Login reads the cashier's own users row. Writes stay blocked.
GRANT SELECT             ON users             TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON purchases         TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON purchase_items    TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON suppliers         TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON supplier_payments TO cashier_role;
DENY  INSERT, UPDATE, DELETE        ON users             TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON sales_returns      TO cashier_role;
DENY  SELECT, INSERT, UPDATE, DELETE ON return_items      TO cashier_role;
GO

-- Keep the existing login query, but limit cashier reads to the mapped
-- database user. USER_NAME() also handles a SQL login with a different name.
IF OBJECT_ID(N'dbo.StoreUserAccess', N'IF') IS NULL
    EXEC(N'CREATE FUNCTION dbo.StoreUserAccess(@username varchar(50))
           RETURNS TABLE WITH SCHEMABINDING
           AS RETURN SELECT 1 AS allowed
           WHERE @username = USER_NAME() OR IS_MEMBER(N''cashier_role'') = 0');
GO
IF OBJECT_ID(N'dbo.StoreUserPolicy', N'SP') IS NULL
    CREATE SECURITY POLICY dbo.StoreUserPolicy
        ADD FILTER PREDICATE dbo.StoreUserAccess(username) ON dbo.users
        WITH (STATE = ON);
GO

-- Example login provisioning (repeat per staff member; done by an admin via
-- backend.services.auth_service.register, which wraps this in code):
-- CREATE LOGIN jane_cashier WITH PASSWORD = '<strong password>';
-- CREATE USER jane_cashier FOR LOGIN jane_cashier;
-- ALTER ROLE cashier_role ADD MEMBER jane_cashier;

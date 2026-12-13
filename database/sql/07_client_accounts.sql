-- Server mode only. Windows clients can resolve a login, never read password hashes.
IF DATABASE_PRINCIPAL_ID(N'store_client') IS NULL
    CREATE ROLE store_client;
GO
CREATE OR ALTER PROCEDURE dbo.StoreLogin @username nvarchar(128)
WITH EXECUTE AS OWNER
AS
BEGIN
    SET NOCOUNT ON;
    SELECT SUSER_SNAME(d.sid)
    FROM sys.database_principals d JOIN dbo.users u ON u.username = d.name
    WHERE d.type = 'S' AND d.principal_id > 4 AND d.name = @username;
END;
GO
GRANT EXECUTE ON dbo.StoreLogin TO store_client;
GO
-- Each SQL login can update only its own bcrypt hash after changing its SQL password.
CREATE OR ALTER PROCEDURE dbo.StoreSetPasswordHash @digest varchar(255)
AS
BEGIN
    SET NOCOUNT ON;
    UPDATE dbo.users SET password_hash = @digest, updated_at = SYSUTCDATETIME()
        WHERE username = USER_NAME() AND is_active = 1;
    IF @@ROWCOUNT <> 1 THROW 51004, 'Account is unavailable.', 1;
END;
GO
GRANT EXECUTE ON dbo.StoreSetPasswordHash TO admin_role, cashier_role;


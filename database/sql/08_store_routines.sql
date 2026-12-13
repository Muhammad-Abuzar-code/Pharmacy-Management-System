-- Run after tables, indexes and staff roles. The caller owns the transaction.
USE MedicalStoreDB;
GO
CREATE OR ALTER PROCEDURE dbo.StoreStockSummary
AS
BEGIN
    SET NOCOUNT ON;
    SELECT m.medicine_id, m.name, m.units_per_strip, m.strips_per_box,
           SUM(CASE WHEN b.expiry_date >= CONVERT(date, GETDATE())
                    THEN CONVERT(bigint,b.total_base_quantity) - b.quarantined_quantity ELSE 0 END) AS sellable,
           COALESCE(SUM(CONVERT(bigint,b.quarantined_quantity)),0) AS quarantined
    FROM dbo.medicines AS m
    LEFT JOIN dbo.inventory_batches AS b ON b.medicine_id=m.medicine_id
    WHERE m.is_active=1
    GROUP BY m.medicine_id, m.name, m.units_per_strip, m.strips_per_box
    ORDER BY m.name, m.medicine_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.StoreAvailableBatches @medicine_id int
AS
BEGIN
    SET NOCOUNT ON;
    SELECT inventory_batch_id, medicine_id, purchase_item_id, batch_number, expiry_date,
           total_base_quantity, quarantined_quantity, created_at, updated_at
    FROM dbo.inventory_batches
    WHERE medicine_id=@medicine_id AND expiry_date >= CONVERT(date, GETDATE())
      AND total_base_quantity > quarantined_quantity
    ORDER BY expiry_date, inventory_batch_id;
END;
GO
-- SCOPE_IDENTITY returns only the caller's inserted ID even with enabled triggers.
CREATE OR ALTER PROCEDURE dbo.StoreAddSupplierPayment
    @purchase_id int, @user_id int, @amount decimal(12,2), @payment_date date,
    @payment_method varchar(20), @reference_note nvarchar(255)
AS
BEGIN
    SET NOCOUNT ON;
    INSERT dbo.supplier_payments(purchase_id, user_id, amount, payment_date, payment_method, reference_note)
    VALUES (@purchase_id, @user_id, @amount, @payment_date, @payment_method, @reference_note);
    SELECT CONVERT(int,SCOPE_IDENTITY()) AS payment_id;
END;
GO
CREATE OR ALTER PROCEDURE dbo.StoreAddReturnItem
    @return_id int, @sale_item_id int, @boxes int, @strips int, @units int,
    @base_quantity int, @refund decimal(12,2), @resellable bit
AS
BEGIN
    SET NOCOUNT ON;
    INSERT dbo.return_items(return_id, sale_item_id, quantity_boxes, quantity_strips, quantity_units,
                            total_base_quantity, refund_amount, resellable)
    VALUES (@return_id, @sale_item_id, @boxes, @strips, @units, @base_quantity, @refund, @resellable);
    SELECT CONVERT(int,SCOPE_IDENTITY()) AS return_item_id;
END;
GO
CREATE OR ALTER TRIGGER dbo.TR_supplier_payments_balance
ON dbo.supplier_payments AFTER INSERT, UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    -- Include both invoices when an existing payment changes purchase.
    DECLARE @balances TABLE (purchase_id int PRIMARY KEY, total decimal(12,2), paid decimal(38,2));
    INSERT @balances
    SELECT p.purchase_id, p.total_amount, COALESCE(SUM(sp.amount),0)
    FROM (SELECT purchase_id FROM inserted UNION SELECT purchase_id FROM deleted) AS changed
    JOIN dbo.purchases AS p WITH (UPDLOCK,HOLDLOCK) ON p.purchase_id=changed.purchase_id
    LEFT JOIN dbo.supplier_payments AS sp WITH (HOLDLOCK) ON sp.purchase_id=p.purchase_id
    GROUP BY p.purchase_id, p.total_amount;

    IF EXISTS (SELECT 1 FROM @balances WHERE paid > total)
        THROW 51001, 'Supplier payments exceed the purchase total.', 1;

    UPDATE p SET payment_status=s.new_status, updated_at=SYSUTCDATETIME()
    FROM dbo.purchases AS p
    JOIN @balances AS b ON b.purchase_id=p.purchase_id
    CROSS APPLY (VALUES (CASE WHEN b.paid=0 THEN 'Unpaid' WHEN b.paid=b.total THEN 'Paid'
                              ELSE 'Partial' END)) AS s(new_status)
    WHERE p.payment_status<>s.new_status;
END;
GO
CREATE OR ALTER TRIGGER dbo.TR_return_items_limits
ON dbo.return_items AFTER INSERT, UPDATE
AS
BEGIN
    SET NOCOUNT ON;
    IF EXISTS (
        SELECT 1 FROM inserted AS i
        JOIN dbo.sales_returns AS r ON r.return_id=i.return_id
        JOIN dbo.sale_items AS si ON si.sale_item_id=i.sale_item_id
        WHERE r.sale_id<>si.sale_id
    )
        THROW 51002, 'The returned item belongs to another sale.', 1;

    -- Validate all earlier refunds plus every row of this statement together.
    IF EXISTS (
        SELECT 1 FROM (SELECT DISTINCT sale_item_id FROM inserted) AS changed
        JOIN dbo.sale_items AS si WITH (UPDLOCK,HOLDLOCK) ON si.sale_item_id=changed.sale_item_id
        JOIN dbo.return_items AS ri WITH (HOLDLOCK) ON ri.sale_item_id=si.sale_item_id
        GROUP BY si.sale_item_id, si.total_base_quantity, si.line_total, si.discount_amount, si.tax_amount
        HAVING SUM(CONVERT(bigint,ri.total_base_quantity)) > si.total_base_quantity
            OR SUM(ri.refund_amount) > si.line_total - si.discount_amount + si.tax_amount
    )
        THROW 51003, 'Returns exceed the quantity or amount originally sold.', 1;
END;
GO
GRANT EXECUTE ON dbo.StoreStockSummary TO admin_role, cashier_role;
GRANT EXECUTE ON dbo.StoreAvailableBatches TO admin_role, cashier_role;
GRANT EXECUTE ON dbo.StoreAddSupplierPayment TO admin_role;
GRANT EXECUTE ON dbo.StoreAddReturnItem TO admin_role;
DENY EXECUTE ON dbo.StoreAddSupplierPayment TO cashier_role;
DENY EXECUTE ON dbo.StoreAddReturnItem TO cashier_role;
GO

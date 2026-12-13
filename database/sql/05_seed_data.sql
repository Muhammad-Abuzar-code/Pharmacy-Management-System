-- Minimal seed data. Run after 01-04.
USE MedicalStoreDB;
GO

IF NOT EXISTS (SELECT 1 FROM categories)
INSERT INTO categories (name, description) VALUES
    ('Analgesics', 'Pain relief medication'),
    ('Antibiotics', 'Bacterial infection treatment'),
    ('Antacids', 'Digestive and acidity relief');

-- The first admin user must be created through the app (backend.services.auth_service),
-- not with a hand-written INSERT, so its password_hash is a real bcrypt hash rather than
-- plaintext or a placeholder value.

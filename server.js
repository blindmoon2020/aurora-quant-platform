const express = require('express');
const crypto = require('crypto');
const path = require('path');

const app = express();
const PORT = Number(process.env.PORT) || 3000;
const SESSION_TTL_MS = 60 * 60 * 1000;

app.use(express.json({ limit: '64kb' }));
app.use(express.static(path.join(__dirname, 'public')));

function loadEncryptionKey() {
    const rawKey = (process.env.AURORA_VAULT_ENCRYPTION_KEY || '').trim();
    if (rawKey) {
        if (/^[0-9a-fA-F]{64}$/.test(rawKey)) {
            return Buffer.from(rawKey, 'hex');
        }
        const b64 = Buffer.from(rawKey, 'base64');
        if (b64.length === 32) {
            return b64;
        }
        throw new Error('AURORA_VAULT_ENCRYPTION_KEY must be a 32-byte hex or base64 key');
    }
    return crypto.randomBytes(32);
}

const ENCRYPTION_KEY = loadEncryptionKey();
const IV_LENGTH = 12;

function encryptVaultData(obj) {
    const iv = crypto.randomBytes(IV_LENGTH);
    const cipher = crypto.createCipheriv('aes-256-gcm', ENCRYPTION_KEY, iv);
    const plaintext = Buffer.from(JSON.stringify(obj), 'utf8');
    const encrypted = Buffer.concat([cipher.update(plaintext), cipher.final()]);
    const tag = cipher.getAuthTag();
    return `${iv.toString('hex')}:${tag.toString('hex')}:${encrypted.toString('hex')}`;
}

let sessionState = {
    authVerified: false,
    expiresAt: 0,
    userProfile: 'Pending KYC',
    activeAAV: 50000,
    portfolio: [
        { symbol: 'XAUUSD', exchange: 'COMEX', current: 25, target: 30, basePrice: 2045.50 },
        { symbol: 'BRENT', exchange: 'ICE', current: 20, target: 20, basePrice: 82.10 },
        { symbol: 'WHEAT', exchange: 'CBOT', current: 15, target: 20, basePrice: 654.20 }
    ]
};

function hasActiveSession() {
    return sessionState.authVerified && Date.now() < sessionState.expiresAt;
}

app.post('/api/auth/verify-psych', (req, res) => {
    const riskScore = String(req.body?.riskScore ?? '');
    if (!['1', '2', '3'].includes(riskScore)) {
        return res.status(400).json({ error: 'Invalid riskScore value' });
    }
    sessionState.authVerified = true;
    sessionState.expiresAt = Date.now() + SESSION_TTL_MS;
    sessionState.userProfile = riskScore === '1' ? 'Ultra-Conservative' : 'Institutional Balanced';

    return res.json({
        success: true,
        message: 'Institutional Vault Unlocked',
        encryptedToken: encryptVaultData({
            userProfile: sessionState.userProfile,
            activeAAV: sessionState.activeAAV,
            expiresAt: sessionState.expiresAt
        })
    });
});

app.get('/api/portfolio/data', (req, res) => {
    if (!hasActiveSession()) {
        return res.status(403).json({ error: 'Access Denied: Zero-Trust Security Policy Enforced' });
    }
    return res.json(sessionState);
});

app.post('/api/portfolio/update-capital', (req, res) => {
    if (!hasActiveSession()) {
        return res.status(403).json({ error: 'Access Denied: Session required' });
    }
    const parsed = Number(req.body?.newAAV);
    if (!Number.isFinite(parsed) || parsed <= 0 || parsed > 1e12) {
        return res.status(400).json({ error: 'Invalid Capital Value' });
    }
    sessionState.activeAAV = parsed;
    return res.json({ success: true, activeAAV: sessionState.activeAAV });
});

app.listen(PORT, () => {
    console.log(`[AURORA ENTERPRISE CORE] Secure server running on port ${PORT}`);
});

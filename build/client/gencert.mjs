import fs from 'node:fs';
import path from 'node:path';
import forge from 'node-forge';

const outDir = process.argv[2];
const pki = forge.pki;
const keys = pki.rsa.generateKeyPair(2048);
const cert = pki.createCertificate();
cert.publicKey = keys.publicKey;
cert.serialNumber = '01' + Date.now().toString(16);
cert.validity.notBefore = new Date(Date.now() - 24 * 3600 * 1000);
cert.validity.notAfter = new Date(Date.now() + 10 * 365 * 24 * 3600 * 1000);
const attrs = [{ name: 'commonName', value: 'ReAgent Local Workbench' }, { name: 'organizationName', value: 'ReAgent' }];
cert.setSubject(attrs);
cert.setIssuer(attrs);
cert.setExtensions([
  { name: 'basicConstraints', cA: true, critical: true },
  { name: 'keyUsage', keyCertSign: true, digitalSignature: true, keyEncipherment: true, critical: true },
  { name: 'extKeyUsage', serverAuth: true },
  { name: 'subjectAltName', altNames: [
    { type: 2, value: 'localhost' },
    { type: 7, ip: '127.0.0.1' },
    { type: 7, ip: '::1' },
  ] },
]);
cert.sign(keys.privateKey, forge.md.sha256.create());

fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, 'key.pem'), pki.privateKeyToPem(keys.privateKey));
fs.writeFileSync(path.join(outDir, 'cert.pem'), pki.certificateToPem(cert));
const der = Buffer.from(forge.asn1.toDer(pki.certificateToAsn1(cert)).getBytes(), 'binary');
fs.writeFileSync(path.join(outDir, 'reagent-ca.cer'), der);
const { createHash } = await import('node:crypto');
console.log('thumbprint', createHash('sha1').update(der).digest('hex').toUpperCase());

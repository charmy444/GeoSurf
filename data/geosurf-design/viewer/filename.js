// Some ZIP tools display UTF-8 filenames as the Windows OEM code page (CP866).
const geosurfFilename = (() => {
  const oem = new TextDecoder('ibm866');
  const utf8 = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
  const high = oem.decode(Uint8Array.from({ length: 128 }, (_, index) => index + 128));
  const legacyBytes = new Map(Array.from(high, (character, index) => [character, index + 128]));

  return name => {
    if (!/[╨╤]/u.test(name)) return name;
    const bytes = Array.from(name, character => {
      const code = character.codePointAt(0);
      return code < 128 ? code : legacyBytes.get(character);
    });
    if (bytes.includes(undefined)) return name;
    try {
      const decoded = utf8.decode(Uint8Array.from(bytes));
      return /\p{Script=Cyrillic}/u.test(decoded) && !/[\x00-\x1f\x7f]/u.test(decoded) ? decoded : name;
    } catch {
      return name;
    }
  };
})();

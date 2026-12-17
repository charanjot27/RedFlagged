// AWS event-stream binary framing (used by Amazon Transcribe Streaming over WebSocket).
// Message: [total length u32][headers length u32][prelude CRC32][headers][payload][message CRC32]
// Header:  [name length u8][name][type u8 (7 = string)][value length u16][value]
(function (global) {
  "use strict";

  const CRC_TABLE = (() => {
    const table = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c >>> 0;
    }
    return table;
  })();

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
    return (crc ^ 0xffffffff) >>> 0;
  }

  const encoder = new TextEncoder();
  const decoder = new TextDecoder();

  function encodeHeaders(headers) {
    const parts = [];
    let length = 0;
    for (const [name, value] of Object.entries(headers)) {
      const n = encoder.encode(name);
      const v = encoder.encode(value);
      const part = new Uint8Array(1 + n.length + 1 + 2 + v.length);
      const view = new DataView(part.buffer);
      part[0] = n.length;
      part.set(n, 1);
      part[1 + n.length] = 7; // string
      view.setUint16(2 + n.length, v.length, false);
      part.set(v, 4 + n.length);
      parts.push(part);
      length += part.length;
    }
    const out = new Uint8Array(length);
    let offset = 0;
    for (const p of parts) { out.set(p, offset); offset += p.length; }
    return out;
  }

  function encodeMessage(headers, payload) {
    const h = encodeHeaders(headers);
    const total = 12 + h.length + payload.length + 4;
    const out = new Uint8Array(total);
    const view = new DataView(out.buffer);
    view.setUint32(0, total, false);
    view.setUint32(4, h.length, false);
    view.setUint32(8, crc32(out.subarray(0, 8)), false);
    out.set(h, 12);
    out.set(payload, 12 + h.length);
    view.setUint32(total - 4, crc32(out.subarray(0, total - 4)), false);
    return out;
  }

  function decodeMessage(buffer) {
    const bytes = new Uint8Array(buffer);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const total = view.getUint32(0, false);
    const headersLength = view.getUint32(4, false);
    if (total !== bytes.length) throw new Error("event-stream: bad length");
    if (crc32(bytes.subarray(0, 8)) !== view.getUint32(8, false)) throw new Error("event-stream: bad prelude CRC");
    if (crc32(bytes.subarray(0, total - 4)) !== view.getUint32(total - 4, false)) throw new Error("event-stream: bad CRC");
    const headers = {};
    let offset = 12;
    const end = 12 + headersLength;
    while (offset < end) {
      const nameLength = bytes[offset];
      const name = decoder.decode(bytes.subarray(offset + 1, offset + 1 + nameLength));
      offset += 1 + nameLength;
      const type = bytes[offset];
      offset += 1;
      if (type !== 7) throw new Error("event-stream: unsupported header type " + type);
      const valueLength = view.getUint16(offset, false);
      offset += 2;
      headers[name] = decoder.decode(bytes.subarray(offset, offset + valueLength));
      offset += valueLength;
    }
    const payload = bytes.subarray(end, total - 4);
    return { headers, payload };
  }

  function audioEvent(pcmBytes) {
    return encodeMessage(
      { ":content-type": "application/octet-stream", ":event-type": "AudioEvent", ":message-type": "event" },
      pcmBytes,
    );
  }

  global.EventStream = { crc32, encodeMessage, decodeMessage, audioEvent, decoder };
})(window);

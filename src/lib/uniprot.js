export const UNIPROT_RX =
  /^([OPQ]\d[A-Z0-9]{3}\d|[A-NR-Z]\d[A-Z][A-Z0-9]{2}\d(?:[A-Z0-9]{3}\d)?)$/i

export const UNIPROT_PATTERN =
  '^([OPQ]\\d[A-Z0-9]{3}\\d|[A-NR-Z]\\d[A-Z][A-Z0-9]{2}\\d(?:[A-Z0-9]{3}\\d)?)$'


export const normalizeUniprot = (s) => String(s || '').trim().toUpperCase()
export const isValidUniprot = (s) => UNIPROT_RX.test(String(s || '').trim())
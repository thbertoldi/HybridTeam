// Measure the actual inline text. The executor has its own context budget.
export const maxSkillBytes = 256 * 1024
const encoder = new TextEncoder()
export const utf8Bytes = text => encoder.encode(text).byteLength

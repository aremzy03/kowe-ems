/**
 * What people actually call Nigerian banks, keyed by CBN/NIBSS bank code.
 *
 * Paystack lists GTBank as "Guaranty Trust Bank" and UBA as "United Bank
 * For Africa", so typing "gtb" or "uba" found nothing. These extra words are
 * matched by the bank search alongside the official name.
 */
export const BANK_ALIASES: Record<string, string> = {
  "044": "access",
  "063": "access diamond",
  "050": "ecobank eco",
  "070": "fidelity",
  "011": "fbn firstbank first bank",
  "214": "fcmb first city monument",
  "058": "gtb gtbank gtco guaranty",
  "082": "keystone",
  "076": "polaris skye",
  "101": "providus",
  "221": "stanbic ibtc",
  "068": "standard chartered scb",
  "232": "sterling",
  "032": "union ubn",
  "033": "uba united bank",
  "035": "wema alat",
  "057": "zenith",
  "50211": "kuda",
  "50515": "moniepoint",
  "999991": "palmpay palm pay",
  "999992": "opay o pay",
};

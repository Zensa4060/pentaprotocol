/**
 * Currency chip — logo + value, used wherever the ProtoCredits balance is
 * shown (profile, store). ProtoCredits are the only currency.
 *
 * The logo is the official currency mark (the same one the web NavBar
 * uses): the "PR" circle — NOT the coin-toss coins. Stored as a
 * white-on-transparent PNG and tinted to the brand gold, matching the
 * web's coloured balance.
 */

import { Image, StyleSheet, Text, View, type StyleProp, type ViewStyle } from "react-native";

import { colors, radii, space } from "@/theme/tokens";

const PROTO = require("../assets/images/proto-credits.png");

/** Brand currency colour (mirrors the web NavBar's ProtoCredits gold). */
const PC_COLOR = "#FFD700";

export type CurrencyKind = "pc";

export interface CurrencyChipProps {
  kind: CurrencyKind;
  value: number;
  /** Coin diameter in px (text scales with it). Default 22. */
  size?: number;
  /** Render as a full bordered tile (home/profile) vs inline chip (store header). */
  variant?: "tile" | "inline";
  style?: StyleProp<ViewStyle>;
}

export function CurrencyChip({ kind, value, size = 22, variant = "inline", style }: CurrencyChipProps) {
  const source = PROTO;
  const label = "PROTOCREDITS";
  const color = PC_COLOR;

  if (variant === "tile") {
    return (
      <View style={[styles.tile, style]}>
        <View style={styles.tileRow}>
          <Image source={source} style={{ width: size, height: size, tintColor: color }} resizeMode="contain" />
          <Text style={[styles.tileValue, { color }]}>{value.toLocaleString()}</Text>
        </View>
        <Text style={styles.tileLabel}>{label}</Text>
      </View>
    );
  }

  return (
    <View style={[styles.inline, style]}>
      <Image source={source} style={{ width: size, height: size, tintColor: color }} resizeMode="contain" />
      <Text style={[styles.inlineValue, { color }]}>{value.toLocaleString()}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  tile: {
    flex: 1,
    height: 76,
    backgroundColor: colors.bgCard,
    borderRadius: radii.md,
    borderWidth: 1,
    borderColor: colors.border,
    alignItems: "center",
    justifyContent: "center",
    gap: 2,
    paddingHorizontal: space[3],
  },
  tileRow: { flexDirection: "row", alignItems: "center", gap: space[2] },
  tileValue: { fontSize: 22, fontWeight: "900", letterSpacing: 0.5 },
  tileLabel: {
    color: colors.textMuted,
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 1.4,
  },
  inline: { flexDirection: "row", alignItems: "center", gap: 6 },
  inlineValue: { fontSize: 14, fontWeight: "800" },
});

import { permanentRedirect } from "next/navigation";

/**
 * /store/buyps used to open the "Buy PentaShards" modal. PentaShards were
 * retired (single-currency change), so old links now land on the
 * ProtoCredit top-up instead. Remove this route after 2027-06-30, together
 * with the other legacy compatibility code (backend/app/core/legacy_compat.py).
 */
export default function StoreBuyPentaShardsRedirect() {
  permanentRedirect("/store/buypc");
}

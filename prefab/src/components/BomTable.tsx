import type { BomLine } from "../lib/types";

type Props = {
  bom: BomLine[];
  currency: string;
  total: number;
};

export default function BomTable({ bom, currency, total }: Props) {
  if (bom.length === 0) {
    return <div className="text-slate-500 italic text-sm">BOM not yet generated.</div>;
  }
  return (
    <table className="w-full text-sm font-mono">
      <thead>
        <tr className="text-left text-slate-400 border-b border-slate-800">
          <th className="py-2 pr-2">Ref</th>
          <th className="py-2 pr-2">Part</th>
          <th className="py-2 pr-2 text-right">Qty</th>
          <th className="py-2 pr-2 text-right">Unit</th>
          <th className="py-2 pl-2 text-right">Line</th>
        </tr>
      </thead>
      <tbody>
        {bom.map((line) => (
          <tr key={line.ref} className="border-b border-slate-800/60">
            <td className="py-1.5 pr-2 text-slate-300">{line.ref}</td>
            <td className="py-1.5 pr-2">{line.part_id}</td>
            <td className="py-1.5 pr-2 text-right">{line.qty}</td>
            <td className="py-1.5 pr-2 text-right">{line.unit_price.toFixed(2)}</td>
            <td className="py-1.5 pl-2 text-right">
              {(line.qty * line.unit_price).toFixed(2)}
            </td>
          </tr>
        ))}
        <tr>
          <td colSpan={4} className="py-2 pr-2 text-right text-slate-400">
            Total
          </td>
          <td className="py-2 pl-2 text-right font-semibold text-emerald-400">
            {total.toFixed(2)} {currency}
          </td>
        </tr>
      </tbody>
    </table>
  );
}

import FourGate.Table

open FourGate

def esc (s : String) : String := "\"" ++ s ++ "\""

def rowJson (r : String × String × String × String) : String :=
  "    {\"event\": " ++ esc r.1 ++ ", \"gate\": " ++ esc r.2.1 ++
  ", \"requires\": " ++ esc r.2.2.1 ++ ", \"sets\": " ++ esc r.2.2.2 ++ "}"

def main : IO Unit := do
  let rows := transitionTable.map rowJson
  let order := gateOrder.map (fun g => esc (gateKey g))
  IO.println "{"
  IO.println ("  \"gate_order\": [" ++ String.intercalate ", " order ++ "],")
  IO.println "  \"transitions\": ["
  IO.println (String.intercalate ",\n" rows)
  IO.println "  ]"
  IO.println "}"

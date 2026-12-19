# Recorded FMCSA QCMobile answers (brief 0027)

Made-up carriers in the shape of QCMobile's `carriers` answers; no real company's data. USDOT numbers from 99000001
are outside the range FMCSA has issued. Tests mock `requests`, so nothing here is sent anywhere.

- `carrier_active.json`: `/carriers/99000001`, authorised, Satisfactory.
- `carrier_out_of_service.json`: `/carriers/99000002`, out of service and not allowed to operate.
- `carrier_conditional.json`: `/carriers/99000003`, contract authority only, Conditional.
- `docket_one.json`: `/carriers/docket-number/9900001`, one carrier.
- `docket_two.json`: `/carriers/docket-number/9900002`, two carriers share the MC.
- `not_found.json`: an answer with no carrier.

# Detection report

## Ten random draws of the same events

| detector   | payment spike          | promo spike           | app crash topic        |   false alarms per run |
|:-----------|:-----------------------|:----------------------|:-----------------------|-----------------------:|
| fixed      | 10/10, median 1 d late | 5/10, median 1 d late | 7/10, median 12 d late |                    4.9 |
| rolling    | 10/10, median 0 d late | 7/10, median 0 d late | 10/10, median 5 d late |                   37.3 |
| weekday    | 10/10, median 0 d late | 8/10, median 1 d late | 5/10, median 7 d late  |                    6.3 |
| weekday+2  | 10/10, median 1 d late | 3/10, median 1 d late | 5/10, median 11 d late |                    0.5 |
| word pairs | -                      | -                     | 10/10, median 4 d late |                    0   |

## The default run (seed 12)

| detector   | payment spike (days late)   | promo spike (days late)   | app crash topic (days late)   |   false alarms in this run |   false alarms per 30 days (control) |
|:-----------|:----------------------------|:--------------------------|:------------------------------|---------------------------:|-------------------------------------:|
| fixed      | 1                           | missed                    | missed                        |                          2 |                                  1.7 |
| rolling    | 0                           | missed                    | 11.0                          |                         46 |                                 15.5 |
| weekday    | 0                           | missed                    | missed                        |                          3 |                                  1.9 |
| weekday+2  | 1                           | missed                    | 1.0                           |                          0 |                                  0   |
| word pairs | n/a                         | n/a                       | 4.0                           |                          0 |                                  0   |

## Threshold trade-off (spike detector)

|   z_min |   days_in_a_row |   false_alarms_per_30_days |   payment_spike_delay | promo_spike_delay   |
|--------:|----------------:|---------------------------:|----------------------:|:--------------------|
|     3   |               1 |                       3.74 |                     0 | missed              |
|     3.5 |               1 |                       2.81 |                     0 | missed              |
|     4   |               1 |                       1.95 |                     0 | missed              |
|     5   |               1 |                       0.39 |                     1 | missed              |
|     3   |               2 |                       0    |                     1 | missed              |
|     3.5 |               2 |                       0    |                     1 | missed              |
|     4   |               2 |                       0    |                     1 | missed              |
|     5   |               2 |                       0    |                     2 | missed              |

## Company-wide days set aside

day 60

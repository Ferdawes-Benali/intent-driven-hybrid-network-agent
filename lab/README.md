# lab/ — réseau émulé (P1)

- `main.clab.yml` : réseau principal, 6 routeurs FRR (`quay.io/frrouting/frr:9.1.0`) et 5 hôtes.
- `unseen.clab.yml` : topologie de généralisation, 8 routeurs, adressage 172.16/12.
- `configs/base/`, `configs/unseen/` : configurations FRR intégrées de départ.
- `addressing.yaml`, `unseen_addressing.yaml` : plans d'adressage lus par le code.

`make lab-up` copie les configurations dans `var/run/<topo>/` (montées dans
les conteneurs, jamais les fichiers du dépôt), déploie, puis attend OSPF.

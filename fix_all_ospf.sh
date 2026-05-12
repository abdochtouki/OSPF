#!/bin/bash

echo "=== Fixing OSPF on all routers ==="

# Fix ABR1
echo "Configuring ABR1..."
docker exec GNS3.ABR1.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 1.1.1.1
 exit
interface eth0
 ip ospf area 1
 exit
interface eth1
 ip ospf area 0
 exit
interface eth2
 ip ospf area 1
 exit
interface eth3
 ip ospf area 0
 exit
exit
write memory
EOC

# Fix ABR2
echo "Configuring ABR2..."
docker exec GNS3.ABR2.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 2.2.2.2
 exit
interface eth0
 ip ospf area 2
 exit
interface eth1
 ip ospf area 0
 exit
interface eth2
 ip ospf area 2
 exit
interface eth3
 ip ospf area 0
 exit
exit
write memory
EOC

# Fix ABR3
echo "Configuring ABR3..."
docker exec GNS3.ABR3.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 3.3.3.3
 exit
interface eth0
 ip ospf area 0
 exit
interface eth1
 ip ospf area 0
 exit
exit
write memory
EOC

# Fix R1
echo "Configuring R1..."
docker exec GNS3.R1.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 1.1.1.10
 exit
interface eth0
 ip ospf area 1
 exit
exit
write memory
EOC

# Fix R2
echo "Configuring R2..."
docker exec GNS3.R2.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 1.1.1.20
 exit
interface eth0
 ip ospf area 1
 exit
exit
write memory
EOC

# Fix R3
echo "Configuring R3..."
docker exec GNS3.R3.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 2.2.2.30
 exit
interface eth0
 ip ospf area 2
 exit
exit
write memory
EOC

# Fix R4
echo "Configuring R4..."
docker exec GNS3.R4.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh << 'EOC'
configure terminal
no router ospf
router ospf
 router-id 2.2.2.40
 exit
interface eth0
 ip ospf area 2
 exit
exit
write memory
EOC

echo ""
echo "Waiting for OSPF neighbors to form (15 seconds)..."
sleep 15

echo ""
echo "=== OSPF Status on ABR1 ==="
docker exec GNS3.ABR1.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh -c "show ip ospf neighbor"

echo ""
echo "=== OSPF Routes on ABR1 ==="
docker exec GNS3.ABR1.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh -c "show ip route ospf"

echo ""
echo "All routers configured!"

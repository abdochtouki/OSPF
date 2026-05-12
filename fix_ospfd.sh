#!/bin/bash

ROUTERS=(
    "GNS3.ABR1.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.ABR2.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.ABR3.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.R1.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.R2.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.R3.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
    "GNS3.R4.7d424777-66ed-4202-95fb-0e1d6a97e8a7"
)

for router in "${ROUTERS[@]}"; do
    echo "=== Fixing OSPF on $router ==="
    
    # Enable ospfd in daemons config
    docker exec "$router" bash -c "
        # Create daemons file if it doesn't exist
        touch /etc/frr/daemons
        
        # Enable OSPF daemon
        sed -i 's/ospfd=no/ospfd=yes/g' /etc/frr/daemons
        grep -q '^ospfd=' /etc/frr/daemons || echo 'ospfd=yes' >> /etc/frr/daemons
        
        # Also enable zebra and staticd
        sed -i 's/zebra=no/zebra=yes/g' /etc/frr/daemons
        grep -q '^zebra=' /etc/frr/daemons || echo 'zebra=yes' >> /etc/frr/daemons
        
        echo 'Daemons configured:'
        cat /etc/frr/daemons
    "
    
    # Kill existing FRR processes
    docker exec "$router" pkill -f frr 2>/dev/null
    sleep 2
    
    # Start FRR
    docker exec -d "$router" /usr/lib/frr/frrinit.sh start
    sleep 3
    
    # Verify ospfd is running
    if docker exec "$router" pgrep -x "ospfd" > /dev/null; then
        echo "✓ ospfd is running on $router"
    else
        echo "✗ ospfd failed to start on $router"
        # Try alternative start method
        docker exec -d "$router" /usr/lib/frr/ospfd -d
    fi
    
    echo ""
done

echo "=== Verifying OSPF neighbors on ABR1 ==="
sleep 5
docker exec GNS3.ABR1.7d424777-66ed-4202-95fb-0e1d6a97e8a7 vtysh -c "show ip ospf neighbor"
from rdflib import Graph, Namespace, Literal, URIRef
from rdflib.plugins.sparql import prepareQuery
from rdflib.namespace import RDF, RDFS
import xml.etree.ElementTree as ET
from datetime import datetime
import math

class ParkingQueryEngine:
    def __init__(self, ontology_path, locations_path, sensor_path):
        # Initialize namespaces
        self.PARK = Namespace("http://example.org/parking#")
        self.GEO = Namespace("http://www.w3.org/2003/01/geo/wgs84_pos#")
        self.MAL = Namespace("http://example.org/malaysia#")
        
        # Load the RDF graph
        self.graph = Graph()
        self.graph.bind("park", self.PARK)
        self.graph.bind("geo", self.GEO)
        self.graph.bind("mal", self.MAL)
        
        # Parse the data files
        self.graph.parse(ontology_path, format="turtle")
        self.graph.parse(locations_path, format="turtle")
        self._parse_sensor_data(sensor_path)
    
    def _parse_sensor_data(self, sensor_path):
        """Parse XML sensor data and add to RDF graph"""
        tree = ET.parse(sensor_path)
        root = tree.getroot()
        
        for location in root.findall("{http://example.org/parking/sensor#}location"):
            parking_id = location.get("id")
            status_uri = self.PARK[f"status_{parking_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}"]
            
            self.graph.add((status_uri, RDF.type, self.PARK.ParkingStatus))
            self.graph.add((status_uri, self.PARK.forLocation, self.PARK[parking_id]))
            
            timestamp = location.findtext("timestamp")
            if timestamp:
                self.graph.add((status_uri, self.PARK.timestamp, 
                              Literal(timestamp, datatype="http://www.w3.org/2001/XMLSchema#dateTime")))
            
            available = location.findtext("availableSpaces")
            if available:
                self.graph.add((status_uri, self.PARK.availableSpaces, 
                              Literal(available, datatype="http://www.w3.org/2001/XMLSchema#integer")))
            
            status = location.findtext("status")
            if status:
                self.graph.add((status_uri, self.PARK.status, Literal(status)))
    
    def get_all_states(self):
        """Get all Malaysian states from the RDF data"""
        query = """
        PREFIX mal: <http://example.org/malaysia#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        
        SELECT ?state ?stateName
        WHERE {
            ?state a mal:State ;
                   rdfs:label ?stateName .
        }
        ORDER BY ?stateName
        """
        
        results = self.graph.query(query)
        return [{"uri": str(row.state), "name": str(row.stateName)} for row in results]
    
    def get_parking_by_state(self, state_uri):
        """Get all parking locations in a specific state."""
        state_ref = URIRef(state_uri)

        query = prepareQuery("""
            PREFIX park: <http://example.org/parking#>
            PREFIX geo: <http://www.w3.org/2003/01/geo/wgs84_pos#>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT ?parking ?name ?lat ?long ?totalSpaces ?type
            WHERE {
                ?parking park:hasState ?state ;
                        rdfs:label ?name ;
                        park:totalSpaces ?totalSpaces ;
                        geo:lat ?lat ;
                        geo:long ?long .
                OPTIONAL { ?parking park:type ?type }
                FILTER (?state = ?state_uri)
            }
            ORDER BY ?name
        """, initNs={"park": self.PARK, "geo": self.GEO, "rdfs": RDFS})

        results = self.graph.query(query, initBindings={"state_uri": state_ref})

        parking_list = []
        for row in results:
            availability = self._get_current_availability(str(row.parking))

            parking_list.append({
                "id": str(row.parking).split("#")[-1],
                "name": str(row.name),
                "lat": float(row.lat),
                "lng": float(row.long),
                "total_spaces": int(row.totalSpaces),
                "available_spaces": availability.get("available", 0),
                "status": availability.get("status", "unknown"),
                "type": str(row.type) if row.type else "general"
            })

        return parking_list
    
    def _get_current_availability(self, parking_uri):
        """Get current availability for a parking location"""
        parking_ref = URIRef(parking_uri)
        
        # First check if there are any reservations
        query = prepareQuery("""
            PREFIX park: <http://example.org/parking#>
            SELECT ?available
            WHERE {
                ?reservation park:forLocation ?parking ;
                            park:reservedSpaces ?reserved ;
                            park:status "active" .
                BIND (?total - ?reserved AS ?available)
            }
            LIMIT 1
        """, initNs={"park": self.PARK})
        
        results = self.graph.query(query, initBindings={"parking": parking_ref})
        
        if results:
            for row in results:
                return {
                    "available": int(row.available),
                    "status": "operational"
                }
        
        # If no reservations, return total capacity
        query = prepareQuery("""
            PREFIX park: <http://example.org/parking#>
            SELECT ?total
            WHERE {
                ?parking park:totalSpaces ?total .
            }
            LIMIT 1
        """, initNs={"park": self.PARK})
        
        results = self.graph.query(query, initBindings={"parking": parking_ref})
        for row in results:
            return {
                "available": int(row.total),
                "status": "operational"
            }
        
        return {"available": 0, "status": "unknown"}
    
    def get_parking_availability(self, parking_id):
        """Get availability for a specific parking location"""
        parking_uri = f"{self.PARK}{parking_id}"
        return self._get_current_availability(parking_uri)
    
    def get_nearby_parking(self, lat, lng, radius_km=5):
        """Find parking locations within a radius of given coordinates"""
        # Convert km to degrees (approximate)
        radius_deg = radius_km / 111
        
        query = """
        PREFIX park: <http://example.org/parking#>
        PREFIX geo: <http://www.w3.org/2003/01/geo/wgs84_pos#>
        PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX mal: <http://example.org/malaysia#>
        
        SELECT ?parking ?name ?lat ?long ?available ?total ?stateName ?distance
        WHERE {
            ?parking rdfs:label ?name ;
                     geo:lat ?lat ;
                     geo:long ?long ;
                     park:totalSpaces ?total ;
                     park:hasState ?state .
            
            ?state rdfs:label ?stateName .
            
            ?status park:forLocation ?parking ;
                    park:availableSpaces ?available ;
                    park:timestamp ?timestamp .
            
            FILTER (?timestamp > NOW() - "PT1H"^^xsd:duration && ?available > 0)
            
            BIND ((?lat - %f) * (?lat - %f) + (?long - %f) * (?long - %f) AS ?distanceSq)
            BIND (sqrt(?distanceSq) * 111 AS ?distance)  # Convert to km
            FILTER (?distance <= %f)
        }
        ORDER BY ?distance
        LIMIT 10
        """ % (lat, lat, lng, lng, radius_km)
        
        results = self.graph.query(query)
        
        parking_list = []
        for row in results:
            parking_list.append({
                "id": str(row.parking).split("#")[-1],
                "name": str(row.name),
                "lat": float(row.lat),
                "lng": float(row.long),
                "available": int(row.available),
                "total": int(row.total),
                "state": str(row.stateName),
                "distance": float(row.distance)
            })
        
        return parking_list
    
    
    def get_parking_by_id(self, parking_id):
        parking_uri = self.PARK[parking_id]
        
        query = prepareQuery("""
            PREFIX park: <http://example.org/parking#>
            PREFIX geo: <http://www.w3.org/2003/01/geo/wgs84_pos#>
            PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

            SELECT ?name ?lat ?long ?totalSpaces ?type
            WHERE {
                ?parking rdfs:label ?name ;
                        geo:lat ?lat ;
                        geo:long ?long ;
                        park:totalSpaces ?totalSpaces .
                OPTIONAL { ?parking park:type ?type }
                FILTER (?parking = ?p)
            }
            LIMIT 1
        """, initNs={"park": self.PARK, "geo": self.GEO, "rdfs": RDFS})

        results = self.graph.query(query, initBindings={"p": URIRef(parking_uri)})
        for row in results:
            availability = self._get_current_availability(str(parking_uri))
            return {
                "id": parking_id,
                "name": str(row.name),
                "lat": float(row.lat),
                "lng": float(row.long),
                "total_spaces": int(row.totalSpaces),
                "available_spaces": availability.get("available", 0),
                "status": availability.get("status", "unknown"),
                "type": str(row.type) if row.type else "general"
            }
        return None
    
    def get_reserved_count(parking_id):
        """Count active reservations for a parking location"""
        query = """
            PREFIX park: <http://example.org/parking#>
            SELECT (SUM(?reserved) as ?total_reserved)
            WHERE {
                ?reservation park:forLocation park:%s ;
                            park:reservedSpaces ?reserved ;
                            park:status "active" .
            }
        """ % parking_id
        
        results = query_engine.graph.query(query)
        for row in results:
            return int(row.total_reserved) if row.total_reserved else 0
        return 0

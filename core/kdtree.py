import math

class Node:
    def __init__(self, point, tds_value, left=None, right=None):
        self.point = point        # Tuple: (Latitude, Longitude)
        self.tds_value = tds_value # Integer: TDS in ppm
        self.left = left          
        self.right = right        

class CustomKDTree:
    def __init__(self):
        self.root = None

    def build(self, data_list):
        print(f"Building Custom KD-Tree for {len(data_list)} spatial points...")
        self.root = self._build_recursive(data_list, depth=0)
        print("KD-Tree built successfully!")

    def _build_recursive(self, data_list, depth):
        if not data_list:
            return None
            
        k = len(data_list[0][0]) 
        axis = depth % k
        data_list.sort(key=lambda x: x[0][axis])
        
        median_idx = len(data_list) // 2
        
        node = Node(
            point=data_list[median_idx][0],
            tds_value=data_list[median_idx][1],
            left=self._build_recursive(data_list[:median_idx], depth + 1),
            right=self._build_recursive(data_list[median_idx + 1:], depth + 1)
        )
        return node

    def euclidean_distance(self, point1, point2):
        return math.sqrt((point1[0] - point2[0])**2 + (point1[1] - point2[1])**2)

    def nearest_neighbor(self, target_point):
        best_node = None
        best_dist = float('inf')

        def _search_recursive(node, depth):
            nonlocal best_node, best_dist
            
            if node is None:
                return

            current_dist = self.euclidean_distance(node.point, target_point)
            if current_dist < best_dist:
                best_dist = current_dist
                best_node = node

            axis = depth % 2
            
            if target_point[axis] < node.point[axis]:
                good_side, bad_side = node.left, node.right
            else:
                good_side, bad_side = node.right, node.left

            _search_recursive(good_side, depth + 1)

            if abs(target_point[axis] - node.point[axis]) < best_dist:
                _search_recursive(bad_side, depth + 1)

        print(f"Traversing KD-Tree to find nearest neighbor to {target_point}...")
        _search_recursive(self.root, depth=0)
        
        if best_node:
             print(f"Found nearest point with TDS {best_node.tds_value} (Distance: {best_dist:.4f})")
             return best_node.tds_value
        return None
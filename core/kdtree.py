"""A small hand-written 2-D KD-tree for nearest-neighbour TDS lookup.

Class names and attributes must stay stable: the built index is pickled
(spatial_engine/groundwater_index.pkl) and unpickling resolves these classes.
"""
import logging
import math

logger = logging.getLogger(__name__)


class Node:
    def __init__(self, point, tds_value, left=None, right=None):
        self.point = point          # Tuple: (Latitude, Longitude)
        self.tds_value = tds_value  # Integer: TDS in ppm
        self.left = left
        self.right = right


class CustomKDTree:
    def __init__(self):
        self.root = None

    def build(self, data_list):
        logger.info("Building KD-tree for %d spatial points", len(data_list))
        self.root = self._build_recursive(list(data_list), depth=0)

    def _build_recursive(self, data_list, depth):
        if not data_list:
            return None
        k = len(data_list[0][0])
        axis = depth % k
        data_list.sort(key=lambda x: x[0][axis])
        median_idx = len(data_list) // 2
        return Node(
            point=data_list[median_idx][0],
            tds_value=data_list[median_idx][1],
            left=self._build_recursive(data_list[:median_idx], depth + 1),
            right=self._build_recursive(data_list[median_idx + 1:], depth + 1),
        )

    @staticmethod
    def euclidean_distance(point1, point2):
        return math.sqrt((point1[0] - point2[0]) ** 2 + (point1[1] - point2[1]) ** 2)

    def nearest_with_distance(self, target_point):
        """Return (tds_value, distance_in_degrees) of the nearest sample, or (None, inf)."""
        best_node = None
        best_dist = float("inf")

        def _search(node, depth):
            nonlocal best_node, best_dist
            if node is None:
                return
            dist = self.euclidean_distance(node.point, target_point)
            if dist < best_dist:
                best_dist, best_node = dist, node
            axis = depth % 2
            if target_point[axis] < node.point[axis]:
                good, bad = node.left, node.right
            else:
                good, bad = node.right, node.left
            _search(good, depth + 1)
            if abs(target_point[axis] - node.point[axis]) < best_dist:
                _search(bad, depth + 1)

        _search(self.root, 0)
        if best_node is None:
            return None, float("inf")
        return best_node.tds_value, best_dist

    def nearest_neighbor(self, target_point):
        return self.nearest_with_distance(target_point)[0]

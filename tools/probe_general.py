"""Full legacy.general surface."""
import azlmbr.legacy.general as general

names = [n for n in dir(general) if not n.startswith("_")]
print(len(names))
print(names)
print("level:", general.get_current_level_name())
print("view pos:", general.get_current_view_position())

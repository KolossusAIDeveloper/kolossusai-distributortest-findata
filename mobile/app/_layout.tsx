import { Tabs } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { StatusBar } from 'expo-status-bar';
import { COLORS } from '@/lib/mockData';

type IconName = React.ComponentProps<typeof Ionicons>['name'];

function TabIcon({ name, color }: { name: IconName; color: string }) {
  return <Ionicons name={name} size={22} color={color} />;
}

export default function RootLayout() {
  return (
    <>
      <StatusBar style="light" backgroundColor={COLORS.bg} />
      <Tabs
        screenOptions={{
          tabBarStyle: {
            backgroundColor: COLORS.card,
            borderTopColor: COLORS.border,
            borderTopWidth: 1,
            height: 60,
            paddingBottom: 8,
          },
          tabBarActiveTintColor: COLORS.primary,
          tabBarInactiveTintColor: COLORS.muted,
          tabBarLabelStyle: { fontSize: 11, fontWeight: '600' },
          headerStyle: { backgroundColor: COLORS.bg },
          headerTintColor: COLORS.text,
          headerTitleStyle: { fontWeight: '700', fontSize: 17 },
        }}
      >
        <Tabs.Screen
          name="(tabs)/index"
          options={{
            title: 'Home',
            tabBarIcon: ({ color }) => <TabIcon name="home" color={color} />,
            headerTitle: 'FinData',
            headerRight: () => (
              <Ionicons
                name="notifications-outline" size={22}
                color={COLORS.textDim} style={{ marginRight: 16 }}
              />
            ),
          }}
        />
        <Tabs.Screen
          name="(tabs)/tips"
          options={{
            title: 'Tips',
            tabBarIcon: ({ color }) => <TabIcon name="bulb" color={color} />,
            headerTitle: "Today's Tips",
          }}
        />
        <Tabs.Screen
          name="(tabs)/market"
          options={{
            title: 'Market',
            tabBarIcon: ({ color }) => <TabIcon name="stats-chart" color={color} />,
            headerTitle: 'Market',
          }}
        />
        <Tabs.Screen
          name="(tabs)/tracker"
          options={{
            title: 'Tracker',
            tabBarIcon: ({ color }) => <TabIcon name="analytics" color={color} />,
            headerTitle: 'Tracker',
          }}
        />
        <Tabs.Screen
          name="(tabs)/profile"
          options={{
            title: 'Profile',
            tabBarIcon: ({ color }) => <TabIcon name="person-circle" color={color} />,
            headerTitle: 'Profile',
          }}
        />
      </Tabs>
    </>
  );
}

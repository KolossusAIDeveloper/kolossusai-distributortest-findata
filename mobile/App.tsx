import React from 'react';
import {NavigationContainer} from '@react-navigation/native';
import {createBottomTabNavigator} from '@react-navigation/bottom-tabs';
import {SafeAreaProvider} from 'react-native-safe-area-context';
import {StatusBar, Text} from 'react-native';

import HomeScreen from './src/screens/HomeScreen';
import TipsScreen from './src/screens/TipsScreen';
import MarketScreen from './src/screens/MarketScreen';
import TrackerScreen from './src/screens/TrackerScreen';
import ProfileScreen from './src/screens/ProfileScreen';

const Tab = createBottomTabNavigator();

const TAB_ICONS: Record<string, string> = {
  Home: '🏠',
  Tips: '🎯',
  Market: '📈',
  Tracker: '📊',
  Profile: '👤',
};

export default function App() {
  return (
    <SafeAreaProvider>
      <NavigationContainer>
        <StatusBar barStyle="light-content" backgroundColor="#0d1117" />
        <Tab.Navigator
          screenOptions={({route}) => ({
            tabBarIcon: () => (
              <Text style={{fontSize: 20}}>{TAB_ICONS[route.name]}</Text>
            ),
            tabBarStyle: {
              backgroundColor: '#161b22',
              borderTopColor: '#30363d',
              paddingBottom: 4,
              height: 60,
            },
            tabBarLabelStyle: {
              fontSize: 11,
              fontWeight: '600',
            },
            tabBarActiveTintColor: '#58a6ff',
            tabBarInactiveTintColor: '#8b949e',
            headerStyle: {backgroundColor: '#0d1117'},
            headerTintColor: '#c9d1d9',
            headerTitleStyle: {fontWeight: 'bold'},
          })}>
          <Tab.Screen name="Home" component={HomeScreen} options={{title: 'Morning Brief'}} />
          <Tab.Screen name="Tips" component={TipsScreen} />
          <Tab.Screen name="Market" component={MarketScreen} />
          <Tab.Screen name="Tracker" component={TrackerScreen} />
          <Tab.Screen name="Profile" component={ProfileScreen} />
        </Tab.Navigator>
      </NavigationContainer>
    </SafeAreaProvider>
  );
}
